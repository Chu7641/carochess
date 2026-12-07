"""Trạng thái một phòng chơi Cờ cá ngựa (1–3 bot, thiết kế sẵn 4 ghế cho đợt đấu người)."""

from __future__ import annotations

from typing import Any

from cangua_game import (
    CANGUA_LEVELS,
    COLOR_NAMES,
    COLORS,
    CanguaGame,
    pos_to_dict,
)
from server.game import GameError, Room, Seat, clean_name

RANK_WORDS = {1: "nhất", 2: "nhì", 3: "ba", 4: "bét"}


class CanguaRoom(Room):
    """Phòng chơi Cờ cá ngựa với tối đa 4 ghế (1 Đỏ, 2 Xanh lá, 3 Vàng, 4 Xanh dương)."""

    game_type = "cangua"
    move_error = "Phòng cờ cá ngựa dùng lệnh đổ xúc xắc (roll) và đi ngựa (move_horse)."
    actions = {
        "roll": lambda room, side, msg: room.roll(side),
        "move_horse": lambda room, side, msg: room.move_horse(side, msg.get("horse"), msg.get("jump", False)),
    }

    def __init__(self, code: str, mode: Any, bots: Any = 3, level: Any = 1):
        if mode != "bot":
            raise GameError("Cờ cá ngựa hiện chỉ có chế độ đấu với máy.")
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
        return self.mode == "pvp" and any(self.seats[c] is None for c in self.active_colors)

    def take_seat(self, name: str, token: str | None, prefer: int | None = None) -> int | None:
        side = self.side_of(token)
        if side is not None:
            return side
        order = [prefer] + self.active_colors if prefer in self.active_colors else list(self.active_colors)
        for s in order:
            if s in self.active_colors and self.seats[s] is None:
                self.seats[s] = Seat(clean_name(name), token)
                return s
        return None

    def new_game(self):
        self.engine = CanguaGame(self.active_colors)
        self.history: list[tuple[int, int, int]] = []
        self.current = self.engine.current
        self.winner = 0
        self.win_line = []
        self.request = None
        self.ready = set()
        self.started = self.mode == "bot"
        self.rated = False
        self.log: list[str] = []
        self.fast_forwarding = False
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

    def roll(self, side: int | None):
        if self.winner != 0:
            raise GameError("Ván cờ đã kết thúc.")
        if side is None:
            raise GameError("Bạn đang xem, không thể đổ xúc xắc.")
        if side != self.engine.current:
            raise GameError("Chưa đến lượt bạn.")
        if self.engine.phase != "roll":
            raise GameError("Bạn đã đổ xúc xắc rồi, hãy chọn ngựa để đi.")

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
        if side != self.engine.current:
            raise GameError("Chưa đến lượt bạn.")
        if self.engine.phase != "move":
            raise GameError("Hãy đổ xúc xắc trước khi chọn ngựa.")
        if isinstance(horse, bool) or not isinstance(horse, int) or not (0 <= horse <= 3):
            raise GameError("Ngựa được chọn không hợp lệ.")
        if not isinstance(jump, bool):
            raise GameError("Lựa chọn nhảy không hợp lệ.")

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
            word = RANK_WORDS.get(res["rankPos"], f"hạng {res['rankPos']}")
            self.notice = f"{self._seat_name(side)} về {word}!"
            self._add_log(self.notice)

        self._sync_from_engine()
        self._maybe_fast_forward()

    def undo(self, side: int | None):
        raise GameError("Cờ cá ngựa không hỗ trợ đi lại.")

    def restart(self, side: int | None):
        if side is None:
            raise GameError("Người xem không mở được ván mới.")
        self.new_game()

    def snapshot(self, token: str | None = None, bot_thinking: bool = False) -> dict[str, Any]:
        snap = self.base_snapshot(token, bot_thinking)
        snap["players"] = {str(s): self._seat_snapshot(s) for s in self.active_colors}
        my_side = self.side_of(token)
        legal = (
            self.engine.legal_moves()
            if (self.engine.phase == "move" and my_side == self.engine.current)
            else []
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
            "legalMoves": legal,
            "finished": {str(c): self.engine.finished_count(c) for c in self.active_colors},
            "ranks": list(self.engine.ranks),
            "log": list(self.log),
            "fastForwarding": self.fast_forwarding,
        })
        return snap
