"""Trạng thái một phòng chơi Cờ cá ngựa (đấu máy 1–3 bot và đấu người 2–4 người qua LAN)."""

from __future__ import annotations

import time
from typing import Any

from cangua_game import (
    BLUE,
    CANGUA_LEVELS,
    COLOR_NAMES,
    COLORS,
    GREEN,
    RED,
    YELLOW,
    CanguaGame,
    choose_move,
    pos_to_dict,
)
from server.game import DISCONNECT_GRACE, GameError, Room, Seat, clean_name

RANK_WORDS = {1: "nhất", 2: "nhì", 3: "ba", 4: "bét"}

PVP_COLORS = {
    2: [RED, YELLOW],  # Đối diện nhau trên bàn 15×15 cho công bằng
    3: [RED, GREEN, YELLOW],
    4: [RED, GREEN, YELLOW, BLUE],
}


class CanguaRoom(Room):
    """Phòng chơi Cờ cá ngựa hỗ trợ đấu máy (1–3 bot) và đấu người (2–4 người)."""

    game_type = "cangua"
    keep_seat_on_forfeit = True  # Giữ Seat của người bỏ cuộc giữa ván để tính Elo cuối ván
    move_error = "Phòng cờ cá ngựa dùng lệnh đổ xúc xắc (roll) và đi ngựa (move_horse)."
    actions = {
        "roll": lambda room, side, msg: room.roll(side),
        "move_horse": lambda room, side, msg: room.move_horse(side, msg.get("horse"), msg.get("jump", False)),
    }

    def __init__(self, code: str, mode: Any, bots: Any = 3, level: Any = 1, players: Any = 2):
        if mode not in ("bot", "pvp"):
            raise GameError("Chế độ chơi không hợp lệ.")

        if mode == "bot":
            if isinstance(bots, bool) or not isinstance(bots, int) or not (1 <= bots <= 3):
                raise GameError("Số máy phải từ 1 đến 3.")
            if isinstance(level, bool) or not isinstance(level, int) or not (0 <= level < len(CANGUA_LEVELS)):
                raise GameError("Độ khó không hợp lệ.")
            self.num_bots = bots
            self.active_colors: list[int] = list(range(1, bots + 2))
            self.init_common(code, mode, rows=15, cols=15, level=level, bot_side=None, bot_name=None)
            self.seats: dict[int, Seat | None] = {c: None for c in COLORS}
            bot_label = f"Bot · {CANGUA_LEVELS[level][0]}"
            for c in self.active_colors[1:]:
                self.seats[c] = Seat(bot_label, None)
        else:
            if isinstance(players, bool) or not isinstance(players, int) or players not in PVP_COLORS:
                raise GameError("Số người chơi phải là 2, 3 hoặc 4.")
            self.num_bots = 0
            self.active_colors = list(PVP_COLORS[players])
            self.init_common(code, mode, rows=15, cols=15, level=1, bot_side=None, bot_name=None)
            self.seats = {c: None for c in COLORS}

        self.first_turn_idx = 0
        self.new_game()

    @property
    def bot_side(self) -> int | None:
        """Trả màu của bot đang tới lượt để ThreadedBotDriver dùng chung cho nhiều bot."""
        if not hasattr(self, "seats"):
            return None
        cur = getattr(self, "current", None)
        return cur if self.is_bot_side(cur) else None

    @bot_side.setter
    def bot_side(self, _value: Any):
        pass

    def is_bot_side(self, color: int | None) -> bool:
        if color is None:
            return False
        seat = self.seats.get(color)
        return seat is not None and seat.token is None

    @property
    def waiting(self) -> bool:
        if self.mode != "pvp" or self.started:
            return False
        return any(self.seats[c] is None for c in self.active_colors)

    def take_seat(self, name: str, token: str | None, prefer: int | None = None) -> int | None:
        side = self.side_of(token)
        if side is not None:
            return side
        # Giữa ván đã bắt đầu không cho người mới vào thế ghế bỏ cuộc.
        if self.mode == "pvp" and self.started:
            return None
        order = [prefer] + self.active_colors if prefer in self.active_colors else list(self.active_colors)
        for s in order:
            if s in self.active_colors and self.seats[s] is None:
                self.seats[s] = Seat(clean_name(name), token)
                return s
        return None

    def new_game(self):
        self.engine = CanguaGame(self.active_colors)
        self.engine.current = self.active_colors[self.first_turn_idx % len(self.active_colors)]
        self.history: list[tuple[int, int, int]] = []
        self.current = self.engine.current
        self.winner = 0
        self.win_line = []
        self.request = None
        self.ready = set()
        self.abandoned: list[int] = []
        self.timeout_streaks: dict[int, int] = {c: 0 for c in self.active_colors}
        self.offline_since: dict[int, float] = {}
        self.started = self.mode == "bot"
        self.rated = False
        self.log: list[str] = []
        self.fast_forwarding = False
        self.turn_deadline = None
        self._clock_key = None
        for seat in self.seats.values():
            if seat is not None:
                seat.elo_delta = None

    def _add_log(self, text: str):
        self.log.append(text)
        if len(self.log) > 8:
            self.log = self.log[-8:]

    def _seat_name(self, color: int) -> str:
        s = self.seats.get(color)
        return s.name if s else COLOR_NAMES[color]

    def _sync_from_engine(self):
        if self.engine.is_over and self.abandoned:
            finished_in_order = [c for c in self.engine.ranks if c not in self.abandoned]
            self.engine.ranks = finished_in_order + list(reversed(self.abandoned))
            self.engine.winner = self.engine.ranks[0]
        self.current = self.engine.current
        self.winner = self.engine.winner

    def _all_remaining_are_bots(self) -> bool:
        rem = self.engine.unfinished_colors()
        return len(rem) >= 2 and all(self.is_bot_side(c) for c in rem)

    def _maybe_fast_forward(self):
        if not self.engine.is_over and self._all_remaining_are_bots():
            self.fast_forwarding = True
            self.engine.fast_forward(self.level, max_steps=5000)
            self._add_log("Tua nhanh phần còn lại của các bot.")
            self.fast_forwarding = False
            self._sync_from_engine()

    def _abandon(self, color: int, reason: str):
        """Loại màu `color` khỏi vòng lượt, gỡ ngựa khỏi bàn, xếp hạng cuối trong số người chưa xong."""
        if color in self.abandoned or color in self.engine.ranks:
            return
        self.abandoned.append(color)
        # Đặt vào engine.ranks để engine tự bỏ qua màu này khi chia lượt.
        self.engine.ranks.append(color)
        self.engine.horses[color] = [("abandoned",)] * 4
        msg = f"{self._seat_name(color)} ({COLOR_NAMES[color]}) bỏ cuộc ({reason})."
        self.notice = msg
        self._add_log(msg)

        remaining = self.engine.unfinished_colors()
        if len(remaining) <= 1:
            finished_in_order = [c for c in self.engine.ranks if c not in self.abandoned]
            self.engine.ranks = finished_in_order + remaining + list(reversed(self.abandoned))
            self.engine.winner = self.engine.ranks[0]
            self.engine.phase = "done"
        elif self.engine.current == color:
            self.engine.current = self.engine._next_active_color(color)
            self.engine.phase = "roll"
            self.engine.reroll_streak = 0

        self._sync_from_engine()

    def toggle_ready(self, side: int | None):
        if side is None or self.mode != "pvp":
            raise GameError("Chỉ người chơi trong ván đấu người mới bấm sẵn sàng.")
        if self.started or self.winner != 0:
            raise GameError("Ván đã bắt đầu hoặc đã kết thúc.")
        if self.waiting:
            raise GameError("Đang chờ đủ người chơi.")
        self.ready ^= {side}
        if len(self.ready) == len(self.active_colors):
            self.started = True
            self.ready = set()

    def seat_freed(self, side: int):
        self.ready.discard(side)
        if self.mode == "pvp" and not self.started and self.winner == 0:
            self.started = False

    def sync_clock(self):
        key = (
            len(self.history),
            self.current,
            self.engine.phase,
            self.engine.dice,
            len(self.log),
            self.waiting,
            self.winner,
            self.started,
        )
        if key != self._clock_key:
            self._clock_key = key
            playing = (
                self.mode == "pvp"
                and self.started
                and self.winner == 0
                and not self.waiting
                and self.turn_seconds > 0
            )
            self.turn_deadline = time.monotonic() + self.turn_seconds if playing else None

    def timeout(self):
        if self.winner != 0 or not self.started or self.mode != "pvp":
            return
        c = self.engine.current
        self.timeout_streaks[c] = self.timeout_streaks.get(c, 0) + 1
        if self.timeout_streaks[c] >= 3:
            self._abandon(c, "hết giờ 3 lượt liên tiếp")
            return

        # Hết giờ 1–2 lần: máy đi giúp lượt này (mức Vừa).
        if self.engine.phase == "roll":
            self.engine.roll()
        moves = self.engine.legal_moves()
        if moves:
            horse, jump = choose_move(self.engine, level=1)  # trả (ngựa, có nhảy không)
            res = self.engine.apply(horse, jump)
            self.history.append((c, horse, res["dice"]))
            self._add_log(f"{self._seat_name(c)} hết giờ, máy đi giúp.")
            if res["rankPos"] is not None:
                true_pos = len([x for x in self.engine.ranks if x not in self.abandoned])
                word = RANK_WORDS.get(true_pos, f"hạng {true_pos}")
                self.notice = f"{self._seat_name(c)} về {word}!"
                self._add_log(self.notice)
        else:
            self.engine.resolve_no_move()
            self._add_log(f"{self._seat_name(c)} hết giờ, máy đi giúp.")

        self._sync_from_engine()

    def check_disconnects(self, now: float) -> bool:
        """Gọi định kỳ: ai mất kết nối quá DISCONNECT_GRACE giây giữa ván thì bị tính bỏ cuộc.
        Trả True nếu có thay đổi."""
        if self.mode != "pvp" or not self.started or self.winner != 0:
            self.offline_since.clear()
            return False
        changed = False
        for c in self.active_colors:
            seat = self.seats.get(c)
            if seat is None or seat.online > 0 or c in self.engine.ranks:
                self.offline_since.pop(c, None)
                continue
            since = self.offline_since.setdefault(c, now)
            if now - since >= DISCONNECT_GRACE and self.winner == 0:
                self.offline_since.pop(c, None)
                self._abandon(c, f"mất kết nối quá {DISCONNECT_GRACE} giây")
                changed = True
        return changed

    def forfeit(self, side: int | None, reason: str):
        # Không bỏ cuộc khi bấm "Ván mới" giữa ván (restart sẽ chặn bằng GameError).
        if reason == "bỏ ván giữa chừng":
            return
        if side is not None and self.mode == "pvp" and self.started and self.winner == 0:
            self._abandon(side, reason)

    def ranked_tokens(self) -> list[str]:
        """Danh sách tài khoản theo thứ tự xếp hạng cuối ván để tính Elo nhiều người."""
        tokens = []
        for c in self.engine.ranks:
            seat = self.seats.get(c)
            if seat is not None and seat.token:
                tokens.append(seat.token)
        return tokens

    def roll(self, side: int | None):
        if self.winner != 0:
            raise GameError("Ván cờ đã kết thúc.")
        if side is None:
            raise GameError("Bạn đang xem, không thể đổ xúc xắc.")
        if side in self.abandoned:
            raise GameError("Bạn đã bỏ cuộc ván này.")
        if self.waiting:
            raise GameError("Đang chờ đủ người chơi.")
        if not self.started:
            raise GameError("Ván chưa bắt đầu: tất cả người chơi cần bấm Sẵn sàng.")
        if side != self.engine.current:
            raise GameError("Chưa đến lượt bạn.")
        if self.engine.phase != "roll":
            raise GameError("Bạn đã đổ xúc xắc rồi, hãy chọn ngựa để đi.")

        self.timeout_streaks[side] = 0
        d = self.engine.roll()
        who = f"{self._seat_name(side)} ({COLOR_NAMES[side]})"
        moves = self.engine.legal_moves()
        if moves:
            self._add_log(f"{who} đổ được {d}.")
        else:
            outcome = self.engine.resolve_no_move()
            if outcome == "reroll_blocked":
                self._add_log(f"{who} đổ {d}, bị ngựa mình chặn — được đổ lại!")
            elif outcome == "turn_lost_reroll_limit":
                self._add_log(f"{who} đổ {d}, bị chặn quá 3 lần — mất lượt.")
            elif outcome == "extra_six":
                self._add_log(f"{who} đổ 6, không có nước đi — được đổ thêm lượt.")
            else:
                self._add_log(f"{who} đổ {d}, không có nước đi — mất lượt.")

        self._sync_from_engine()
        self._maybe_fast_forward()

    def move_horse(self, side: int | None, horse: Any, jump: Any = False):
        if self.winner != 0:
            raise GameError("Ván cờ đã kết thúc.")
        if side is None:
            raise GameError("Bạn đang xem, không thể đi ngựa.")
        if side in self.abandoned:
            raise GameError("Bạn đã bỏ cuộc ván này.")
        if self.waiting:
            raise GameError("Đang chờ đủ người chơi.")
        if not self.started:
            raise GameError("Ván chưa bắt đầu: tất cả người chơi cần bấm Sẵn sàng.")
        if side != self.engine.current:
            raise GameError("Chưa đến lượt bạn.")
        if self.engine.phase != "move":
            raise GameError("Hãy đổ xúc xắc trước khi chọn ngựa.")
        if isinstance(horse, bool) or not isinstance(horse, int) or not (0 <= horse <= 3):
            raise GameError("Ngựa được chọn không hợp lệ.")
        if not isinstance(jump, bool):
            raise GameError("Lựa chọn nhảy không hợp lệ.")

        self.timeout_streaks[side] = 0
        try:
            res = self.engine.apply(horse, jump)
        except ValueError as exc:
            raise GameError(str(exc)) from exc

        self.history.append((side, horse, res["dice"]))
        who = f"{self._seat_name(side)} ({COLOR_NAMES[side]})"
        kind = res["kind"]
        if kind == "out":
            desc = "ra quân"
        elif kind == "finish":
            desc = "đưa ngựa về đích!"
        elif kind == "home":
            desc = f"lên bậc {res['to'][1]}"
        elif kind == "jump":
            desc = "đổ 1, nhảy tới cửa chuồng"
        else:
            desc = f"tiến {res['dice']} ô"
        if res["kick"] is not None:
            desc += f", đá ngựa {COLOR_NAMES[res['kick']]} về chuồng!"
        if res["extraTurn"]:
            desc += " (đổ 6, thêm lượt)"
        self._add_log(f"{who} {desc}")

        if res["rankPos"] is not None:
            true_pos = len([x for x in self.engine.ranks if x not in self.abandoned])
            word = RANK_WORDS.get(true_pos, f"hạng {true_pos}")
            self.notice = f"{self._seat_name(side)} về {word}!"
            self._add_log(self.notice)

        self._sync_from_engine()
        self._maybe_fast_forward()

    def undo(self, side: int | None):
        raise GameError("Cờ cá ngựa không hỗ trợ đi lại.")

    def restart(self, side: int | None):
        if side is None:
            raise GameError("Người xem không mở được ván mới.")
        if self.mode == "pvp":
            if self.started and self.winner == 0:
                raise GameError("Ván đang diễn ra, chỉ có thể Rời phòng (bị tính bỏ cuộc).")
            if self.winner != 0:
                self.first_turn_idx = (self.first_turn_idx + 1) % len(self.active_colors)
                # Ghế của người đã rời phòng hẳn (online <= 0) thì nhả ra cho ván sau.
                for c in self.active_colors:
                    s = self.seats.get(c)
                    if s is not None and s.online <= 0 and c in self.abandoned:
                        self.seats[c] = None
        self.new_game()

    def snapshot(self, token: str | None = None, bot_thinking: bool = False) -> dict[str, Any]:
        snap = self.base_snapshot(token, bot_thinking)
        snap["players"] = {str(s): self._seat_snapshot(s) for s in self.active_colors}
        my_side = self.side_of(token)
        legal = (
            self.engine.legal_moves()
            if (self.started and self.engine.phase == "move" and my_side == self.engine.current)
            else []
        )
        public_ranks = (
            list(self.engine.ranks)
            if self.winner != 0
            else [c for c in self.engine.ranks if c not in self.abandoned]
        )
        snap.update({
            "levelName": CANGUA_LEVELS[self.level][0],
            "activeColors": list(self.active_colors),
            "horses": {
                str(c): [pos_to_dict(c, i, self.engine.horses[c][i]) for i in range(4)]
                for c in self.active_colors
            },
            "phase": self.engine.phase,
            "dice": self.engine.dice,
            "diceColor": self.engine.dice_color,
            "diceUsed": self.engine.dice_used,
            "legalMoves": legal,
            "finished": {str(c): self.engine.finished_count(c) for c in self.active_colors},
            "ranks": public_ranks,
            "abandoned": list(self.abandoned),
            "log": list(self.log),
            "fastForwarding": self.fast_forwarding,
        })
        return snap
