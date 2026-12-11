"""Engine trò chơi Cờ cá ngựa (luật chuẩn 15×15, 4 màu, bot 3 mức độ, self-test)."""

from __future__ import annotations

import copy
import random
import secrets
import sys
from typing import Any

RED = 1
GREEN = 2
YELLOW = 3
BLUE = 4
COLORS = (RED, GREEN, YELLOW, BLUE)

COLOR_NAMES = {
    RED: "Đỏ",
    GREEN: "Xanh lá",
    YELLOW: "Vàng",
    BLUE: "Xanh dương",
}

CANGUA_LEVELS = [
    ("Dễ", 0.8),
    ("Vừa", 0.8),
    ("Khó", 0.8),
]

TRACK_LEN = 52
DOOR_DIST = 50
HORSES_PER_COLOR = 4
MAX_REROLL_STREAK = 3

# Chỉ số ô xuất quân trên đường đua 52 ô (theo chiều kim đồng hồ).
START_INDEX = {
    RED: 0,
    GREEN: 13,
    YELLOW: 26,
    BLUE: 39,
}

# Tọa độ (row, col) của 52 ô đường đua chính trên bàn 15×15 (0..14).
TRACK_COORDS: tuple[tuple[int, int], ...] = (
    # 0..4: từ ô xuất quân Đỏ (6,1) đi sang phải
    (6, 1), (6, 2), (6, 3), (6, 4), (6, 5),
    # 5..10: đi lên phía Xanh lá
    (5, 6), (4, 6), (3, 6), (2, 6), (1, 6), (0, 6),
    # 11: cửa chuồng Xanh lá; 12: góc trên phải
    (0, 7), (0, 8),
    # 13..17: từ ô xuất quân Xanh lá (1,8) đi xuống
    (1, 8), (2, 8), (3, 8), (4, 8), (5, 8),
    # 18..23: đi sang phải phía Vàng
    (6, 9), (6, 10), (6, 11), (6, 12), (6, 13), (6, 14),
    # 24: cửa chuồng Vàng; 25: góc dưới phải
    (7, 14), (8, 14),
    # 26..30: từ ô xuất quân Vàng (8,13) đi sang trái
    (8, 13), (8, 12), (8, 11), (8, 10), (8, 9),
    # 31..36: đi xuống phía Xanh dương
    (9, 8), (10, 8), (11, 8), (12, 8), (13, 8), (14, 8),
    # 37: cửa chuồng Xanh dương; 38: góc dưới trái
    (14, 7), (14, 6),
    # 39..43: từ ô xuất quân Xanh dương (13,6) đi lên
    (13, 6), (12, 6), (11, 6), (10, 6), (9, 6),
    # 44..49: đi sang trái phía Đỏ
    (8, 5), (8, 4), (8, 3), (8, 2), (8, 1), (8, 0),
    # 50: cửa chuồng Đỏ; 51: góc trên trái
    (7, 0), (6, 0),
)

assert len(TRACK_COORDS) == TRACK_LEN

# Tọa độ 6 bậc chuồng đích (bậc 1..6) của từng màu.
HOME_COORDS: dict[int, tuple[tuple[int, int], ...]] = {
    RED: ((7, 1), (7, 2), (7, 3), (7, 4), (7, 5), (7, 6)),
    GREEN: ((1, 7), (2, 7), (3, 7), (4, 7), (5, 7), (6, 7)),
    YELLOW: ((7, 13), (7, 12), (7, 11), (7, 10), (7, 9), (7, 8)),
    BLUE: ((13, 7), (12, 7), (11, 7), (10, 7), (9, 7), (8, 7)),
}

# Tọa độ 4 ô đứng trong chuồng xuất phát của từng màu (4 góc 6×6).
YARD_COORDS: dict[int, tuple[tuple[int, int], ...]] = {
    RED: ((1, 1), (1, 4), (4, 1), (4, 4)),
    GREEN: ((1, 10), (1, 13), (4, 10), (4, 13)),
    YELLOW: ((10, 10), (10, 13), (13, 10), (13, 13)),
    BLUE: ((10, 1), (10, 4), (13, 1), (13, 4)),
}


# Bảng 20 ô cho lần đổ khi mọi ngựa còn trong chuồng: mặt 1–5 mỗi mặt 3 ô (15%), mặt 6 có 5 ô (25%).
# 6 ô đầu giữ đúng 1..6 để bốc ô thứ v (v < 6) vẫn ra v + 1 như cách đổ thường.
_BOOSTED_SIX_FACES = [1, 2, 3, 4, 5, 6] + [1, 2, 3, 4, 5] * 2 + [6] * 4
assert len(_BOOSTED_SIX_FACES) == 20


def track_index(color: int, dist: int) -> int:
    return (START_INDEX[color] + dist) % TRACK_LEN


# Ô cửa chuồng (ô ngay dưới làn bậc 1–6) của cả 4 màu: đổ 1 được nhảy tới ô gần nhất phía trước.
DOOR_INDICES = frozenset((START_INDEX[c] + DOOR_DIST) % TRACK_LEN for c in START_INDEX)


def jump_dist(color: int, dist: int) -> int | None:
    """Quãng (tính từ ô xuất quân của màu) của ô cửa chuồng gần nhất phía trước; None nếu không nhảy được.
    Cửa chuồng của chính màu đó nằm ở quãng 50, nên cú nhảy không bao giờ vượt cửa chuồng mình."""
    if not 0 <= dist < DOOR_DIST:
        return None
    for k in range(1, TRACK_LEN):
        if (START_INDEX[color] + dist + k) % TRACK_LEN in DOOR_INDICES:
            return dist + k
    return None


def pos_coord(color: int, horse_idx: int, pos: tuple) -> tuple[int, int] | None:
    kind = pos[0]
    if kind == "yard":
        return YARD_COORDS[color][horse_idx]
    if kind == "track":
        return TRACK_COORDS[track_index(color, pos[1])]
    if kind == "home":
        return HOME_COORDS[color][pos[1] - 1]
    return None  # finished


def pos_to_dict(color: int, horse_idx: int, pos: tuple) -> dict[str, Any]:
    coord = pos_coord(color, horse_idx, pos)
    d: dict[str, Any] = {
        "kind": pos[0],
        "coord": list(coord) if coord is not None else None,
    }
    if pos[0] == "track":
        d["dist"] = pos[1]
        d["trackIdx"] = track_index(color, pos[1])
    elif pos[0] == "home":
        d["step"] = pos[1]
    return d


class CanguaGame:
    """Trạng thái một ván Cờ cá ngựa."""

    def __init__(self, active_colors: list[int] | tuple[int, ...] = COLORS):
        colors = [int(c) for c in active_colors]
        if len(colors) < 2 or any(c not in COLORS for c in colors) or len(set(colors)) != len(colors):
            raise ValueError("Danh sách màu tham gia không hợp lệ.")
        # Giữ thứ tự chiều kim đồng hồ 1 -> 2 -> 3 -> 4.
        self.active_colors: list[int] = [c for c in COLORS if c in colors]
        self.horses: dict[int, list[tuple]] = {
            c: [("yard",) for _ in range(HORSES_PER_COLOR)] for c in COLORS
        }
        self.current: int = self.active_colors[0]
        self.phase: str = "roll"  # "roll" | "move" | "done"
        self.dice: int | None = None
        self.dice_color: int | None = None  # màu vừa đổ ra self.dice
        self.dice_used: bool = False  # số đó đã dùng để đi ngựa chưa (giao diện: dùng rồi thì hiện "?")
        self.reroll_streak: int = 0
        self.ranks: list[int] = []
        self.winner: int = 0

    def clone(self) -> CanguaGame:
        return copy.deepcopy(self)

    @property
    def is_over(self) -> bool:
        return self.winner != 0

    def finished_count(self, color: int) -> int:
        return sum(1 for p in self.horses[color] if p[0] == "finished")

    def unfinished_colors(self) -> list[int]:
        return [c for c in self.active_colors if c not in self.ranks]

    def _next_active_color(self, after_color: int) -> int:
        idx = self.active_colors.index(after_color)
        n = len(self.active_colors)
        for offset in range(1, n + 1):
            cand = self.active_colors[(idx + offset) % n]
            if cand not in self.ranks:
                return cand
        return after_color

    def _own_occupies(self, color: int, target: tuple) -> bool:
        return any(p == target for p in self.horses[color])

    def _opponent_at_track(self, color: int, t_idx: int) -> int | None:
        for other in self.active_colors:
            if other == color:
                continue
            for p in self.horses[other]:
                if p[0] == "track" and track_index(other, p[1]) == t_idx:
                    return other
        return None

    def _all_in_yard(self, color: int) -> bool:
        """Không có ngựa nào đang ngoài bàn (đường đi / bậc về đích), còn ít nhất một ngựa trong chuồng."""
        horses = self.horses[color]
        return any(p[0] == "yard" for p in horses) and not any(p[0] in ("track", "home") for p in horses)

    def roll(self, rng: random.Random | None = None) -> int:
        if self.is_over:
            raise ValueError("Ván cờ đã kết thúc.")
        if self.phase != "roll":
            raise ValueError("Chưa đến bước đổ xúc xắc.")
        if self._all_in_yard(self.current):
            # Chưa có ngựa nào ngoài chuồng: tăng nhẹ tỉ lệ ra 6 (25% thay vì 1/6) để đỡ ngồi chờ lâu.
            v = rng.randrange(20) if rng is not None else secrets.randbelow(20)
            d = _BOOSTED_SIX_FACES[v]
        else:
            d = rng.randint(1, 6) if rng is not None else secrets.randbelow(6) + 1
        self.dice = d
        self.dice_color = self.current
        self.dice_used = False
        self.phase = "move"
        return d

    def _evaluate_horse(self, color: int, horse_idx: int, d: int) -> tuple[dict[str, Any] | None, bool]:
        """Trả (move_dict | None, blocked_by_own)."""
        pos = self.horses[color][horse_idx]
        kind = pos[0]
        if kind == "finished":
            return None, False

        if kind == "yard":
            if d != 6:
                return None, False
            target = ("track", 0)
            if self._own_occupies(color, target):
                return None, True
            t_idx = START_INDEX[color]
            return {
                "horse": horse_idx,
                "from": pos,
                "to": target,
                "toCoord": list(TRACK_COORDS[t_idx]),
                "kind": "out",
                "kick": self._opponent_at_track(color, t_idx),
            }, False

        if kind == "track":
            dist = pos[1]
            if dist < DOOR_DIST:
                new_dist = dist + d
                if new_dist > DOOR_DIST:
                    return None, False
                target = ("track", new_dist)
                if self._own_occupies(color, target):
                    return None, True
                t_idx = track_index(color, new_dist)
                return {
                    "horse": horse_idx,
                    "from": pos,
                    "to": target,
                    "toCoord": list(TRACK_COORDS[t_idx]),
                    "kind": "move",
                    "kick": self._opponent_at_track(color, t_idx),
                }, False
            # Đang ở cửa chuồng (dist == 50): đổ d lên bậc d (1..6).
            if d == 6:
                return {
                    "horse": horse_idx,
                    "from": pos,
                    "to": ("finished",),
                    "toCoord": list(HOME_COORDS[color][5]),
                    "kind": "finish",
                    "kick": None,
                }, False
            target = ("home", d)
            if self._own_occupies(color, target):
                return None, True
            return {
                "horse": horse_idx,
                "from": pos,
                "to": target,
                "toCoord": list(HOME_COORDS[color][d - 1]),
                "kind": "home",
                "kick": None,
            }, False

        if kind == "home":
            step = pos[1]
            if d <= step:
                return None, False
            if d == 6:
                return {
                    "horse": horse_idx,
                    "from": pos,
                    "to": ("finished",),
                    "toCoord": list(HOME_COORDS[color][5]),
                    "kind": "finish",
                    "kick": None,
                }, False
            target = ("home", d)
            if self._own_occupies(color, target):
                return None, True
            return {
                "horse": horse_idx,
                "from": pos,
                "to": target,
                "toCoord": list(HOME_COORDS[color][d - 1]),
                "kind": "home",
                "kick": None,
            }, False

        return None, False

    def legal_moves(self, color: int | None = None, dice: int | None = None) -> list[dict[str, Any]]:
        if self.is_over:
            return []
        c = self.current if color is None else color
        d = self.dice if dice is None else dice
        if d is None:
            return []
        moves = []
        for h in range(HORSES_PER_COLOR):
            mv, _ = self._evaluate_horse(c, h, d)
            if mv is not None:
                mv["jump"] = False
                moves.append(mv)
            jm, _ = self._jump_move(c, h, d)
            if jm is not None:
                moves.append(jm)
        return moves

    def _jump_move(self, color: int, horse_idx: int, d: int) -> tuple[dict[str, Any] | None, bool]:
        """Đổ 1: nhảy tới ô cửa chuồng gần nhất phía trước (người chơi được chọn thay cho đi 1 ô).
        Trả (move | None, bị ngựa mình chặn)."""
        pos = self.horses[color][horse_idx]
        if d != 1 or pos[0] != "track":
            return None, False
        new_dist = jump_dist(color, pos[1])
        if new_dist is None or new_dist == pos[1] + 1:
            return None, False  # cửa chuồng ngay ô kế: trùng với đi 1 ô
        target = ("track", new_dist)
        if self._own_occupies(color, target):
            return None, True
        t_idx = track_index(color, new_dist)
        return {
            "horse": horse_idx,
            "from": pos,
            "to": target,
            "toCoord": list(TRACK_COORDS[t_idx]),
            "kind": "jump",
            "jump": True,
            "kick": self._opponent_at_track(color, t_idx),
        }, False

    def reason_no_move(self, color: int | None = None, dice: int | None = None) -> str:
        """Phân biệt 'blocked_by_own' (được đổ lại) và 'none' (mất lượt)."""
        c = self.current if color is None else color
        d = self.dice if dice is None else dice
        if d is None:
            return "none"
        blocked = False
        for h in range(HORSES_PER_COLOR):
            for mv, is_blocked in (self._evaluate_horse(c, h, d), self._jump_move(c, h, d)):
                if mv is not None:
                    return "has_move"
                if is_blocked:
                    blocked = True
        return "blocked_by_own" if blocked else "none"

    def resolve_no_move(self) -> str:
        """Xử lý khi không có nước hợp lệ: trả 'reroll_blocked' | 'extra_six' | 'turn_lost_reroll_limit' | 'no_move'."""
        if self.is_over or self.phase != "move":
            raise ValueError("Không ở trạng thái xử lý hết nước đi.")
        if self.legal_moves():
            raise ValueError("Vẫn còn nước đi hợp lệ.")
        reason = self.reason_no_move()
        self.phase = "roll"
        if reason == "blocked_by_own":
            self.reroll_streak += 1
            if self.reroll_streak <= MAX_REROLL_STREAK:
                return "reroll_blocked"
            self.reroll_streak = 0
            self.current = self._next_active_color(self.current)
            return "turn_lost_reroll_limit"
        self.reroll_streak = 0
        if self.dice == 6:
            return "extra_six"
        self.current = self._next_active_color(self.current)
        return "no_move"

    def apply(self, horse_idx: int, jump: bool = False) -> dict[str, Any]:
        if self.is_over:
            raise ValueError("Ván cờ đã kết thúc.")
        if self.phase != "move" or self.dice is None:
            raise ValueError("Chưa đổ xúc xắc.")
        if isinstance(horse_idx, bool) or not isinstance(horse_idx, int) or not (0 <= horse_idx < HORSES_PER_COLOR):
            raise ValueError("Số hiệu ngựa không hợp lệ.")
        moves = self.legal_moves()
        chosen = next((m for m in moves if m["horse"] == horse_idx and m["jump"] == bool(jump)), None)
        if chosen is None:
            raise ValueError("Ngựa này không thể đi với số xúc xắc hiện tại.")

        c = self.current
        self.horses[c][horse_idx] = chosen["to"]
        kicked = chosen["kick"]
        if kicked is not None and chosen["to"][0] == "track":
            t_idx = track_index(c, chosen["to"][1])
            for oh in range(HORSES_PER_COLOR):
                op = self.horses[kicked][oh]
                if op[0] == "track" and track_index(kicked, op[1]) == t_idx:
                    self.horses[kicked][oh] = ("yard",)

        self.reroll_streak = 0
        self.dice_used = True
        result = dict(chosen)
        result["color"] = c
        result["dice"] = self.dice
        result["rankPos"] = None
        result["gameOver"] = False
        result["extraTurn"] = False

        if self.finished_count(c) == HORSES_PER_COLOR and c not in self.ranks:
            self.ranks.append(c)
            result["rankPos"] = len(self.ranks)
            remaining = self.unfinished_colors()
            if len(remaining) <= 1:
                self.ranks.extend(remaining)
                self.winner = self.ranks[0]
                self.phase = "done"
                result["gameOver"] = True
                return result
            # Người này đã về đủ 4 ngựa -> chuyển lượt sang người chưa xong kế tiếp.
            self.current = self._next_active_color(c)
            self.phase = "roll"
            return result

        if self.dice == 6:
            self.phase = "roll"
            result["extraTurn"] = True
        else:
            self.current = self._next_active_color(c)
            self.phase = "roll"
        return result

    def progress_score(self, color: int) -> int:
        total = 0
        for p in self.horses[color]:
            if p[0] == "finished":
                total += 57
            elif p[0] == "home":
                total += 51 + p[1]
            elif p[0] == "track":
                total += 1 + p[1]
        return total

    def fast_forward(
        self,
        level_for_color: dict[int, int] | int = 1,
        rng: random.Random | None = None,
        max_steps: int = 5000,
    ) -> int:
        """Tua nhanh phần còn lại bằng bot; trả số bước đã chạy."""
        steps = 0
        while not self.is_over and steps < max_steps:
            if self.phase == "roll":
                self.roll(rng)
            moves = self.legal_moves()
            if moves:
                lvl = level_for_color[self.current] if isinstance(level_for_color, dict) else int(level_for_color)
                horse, jump = choose_move(self, lvl, rng)
                self.apply(horse, jump)
            else:
                self.resolve_no_move()
            steps += 1

        if not self.is_over:
            remaining = self.unfinished_colors()
            remaining.sort(key=lambda c: (-self.progress_score(c), self.active_colors.index(c)))
            self.ranks.extend(remaining)
            self.winner = self.ranks[0]
            self.phase = "done"
        return steps


# ---------- Bot ----------
def _threat_at_track(game: CanguaGame, color: int, t_idx: int) -> float:
    """Ước lượng mức nguy hiểm khi ngựa màu `color` đứng tại ô đường đua `t_idx`."""
    danger = 0.0
    for other in game.active_colors:
        if other == color or other in game.ranks:
            continue
        start_o = START_INDEX[other]
        # Ô xuất quân của đối thủ còn ngựa trong chuồng: đổ 6 là ra quân đá được (1/6).
        if t_idx == start_o and any(p[0] == "yard" for p in game.horses[other]):
            danger += 1.0
        for op in game.horses[other]:
            if op[0] != "track":
                continue
            o_dist = op[1]
            o_idx = track_index(other, o_dist)
            step_diff = (t_idx - o_idx) % TRACK_LEN
            if 1 <= step_diff <= 6 and o_dist + step_diff <= DOOR_DIST:
                danger += 1.0
    return danger


def _opponent_progress_at_track(game: CanguaGame, color: int, t_idx: int) -> int:
    for other in game.active_colors:
        if other == color:
            continue
        for op in game.horses[other]:
            if op[0] == "track" and track_index(other, op[1]) == t_idx:
                return op[1]
    return 0


def choose_move(game: CanguaGame, level: int = 1, rng: random.Random | None = None) -> tuple[int, bool]:
    """Chọn nước đi theo cấp độ (0 Dễ, 1 Vừa, 2 Khó); trả (ngựa, có nhảy không)."""
    moves = game.legal_moves()
    if not moves:
        raise ValueError("Không có nước đi hợp lệ.")
    pick = lambda m: (m["horse"], m["jump"])  # noqa: E731
    if len(moves) == 1:
        return pick(moves[0])
    if level <= 0:
        if rng is not None:
            return pick(rng.choice(moves))
        return pick(moves[secrets.randbelow(len(moves))])

    color = game.current
    has_yard = any(p[0] == "yard" for p in game.horses[color])
    best_score = -10**9
    best_horses: list[tuple[int, bool]] = []

    for mv in moves:
        score = 0.0
        kind = mv["kind"]
        frm = mv["from"]
        to = mv["to"]

        # Ưu tiên cơ bản (mức Vừa): đá > về đích / lên bậc > ra quân > tiến ngựa xa nhất.
        if mv["kick"] is not None:
            opp_dist = _opponent_progress_at_track(game, color, track_index(color, to[1]))
            score += 1000.0 + opp_dist * 4.0

        if kind == "finish":
            score += 850.0
        elif kind == "home":
            score += 620.0 + to[1] * 25.0
        elif kind == "out":
            score += 420.0
        elif kind in ("move", "jump"):
            score += to[1] * 6.0
            if to[1] == DOOR_DIST:
                score += 120.0  # Dừng đúng cửa chuồng rất có lợi

        if level >= 2:
            # Mức Khó: đánh giá rủi ro bị đá tại ô đến và lợi ích thoát vùng nguy hiểm tại ô đi.
            if to[0] == "track":
                to_idx = track_index(color, to[1])
                risk = _threat_at_track(game, color, to_idx)
                weight = 1.0 + to[1] / 25.0  # ngựa càng đi xa càng sợ bị đá
                score -= risk * 140.0 * weight
            if frm[0] == "track":
                from_idx = track_index(color, frm[1])
                cur_threat = _threat_at_track(game, color, from_idx)
                weight = 1.0 + frm[1] / 25.0
                score += cur_threat * 130.0 * weight
                if frm[1] == 0 and has_yard:
                    # Nhường ô xuất quân để ngựa trong chuồng có thể ra.
                    score += 60.0

        if score > best_score + 1e-9:
            best_score = score
            best_horses = [pick(mv)]
        elif abs(score - best_score) <= 1e-9:
            best_horses.append(pick(mv))

    if len(best_horses) == 1:
        return best_horses[0]
    return rng.choice(best_horses) if rng is not None else best_horses[secrets.randbelow(len(best_horses))]


# ---------- Self-test ----------
def self_test():
    print("Bắt đầu self-test Cờ cá ngựa (cangua_game.py)...")

    # 1. Chỉ đổ 6 mới được ra quân
    g = CanguaGame([RED, GREEN])
    for d in (1, 2, 3, 4, 5):
        g.dice, g.phase = d, "move"
        assert g.legal_moves() == [], f"Đổ {d} không được ra quân"
        assert g.reason_no_move() == "none"
    g.dice, g.phase = 6, "move"
    mvs = g.legal_moves()
    assert len(mvs) == 4 and all(m["kind"] == "out" and m["to"] == ("track", 0) for m in mvs)
    print("✓ Test 1: Chỉ đổ 6 mới được ra quân")

    # 1b. Đổ 1: được chọn đi 1 ô hoặc nhảy tới ô cửa chuồng gần nhất phía trước
    g = CanguaGame([RED, GREEN])
    g.horses[RED][0] = ("track", 3)  # ô (6,4); cửa chuồng gần nhất phía trước: Xanh lá (0,7) = quãng 11
    g.dice, g.phase = 1, "move"
    mvs = {(m["to"], m["jump"]) for m in g.legal_moves()}
    assert mvs == {(("track", 4), False), (("track", 11), True)}, mvs
    g.horses[RED][0] = ("track", 45)  # cạnh cuối: cửa chuồng gần nhất là của chính Đỏ (quãng 50)
    assert {(m["to"], m["jump"]) for m in g.legal_moves()} == {(("track", 46), False), (("track", 50), True)}
    g.horses[RED][0] = ("track", 49)  # cửa chuồng ngay ô kế: chỉ một nước, không trùng
    assert [(m["to"], m["jump"]) for m in g.legal_moves()] == [(("track", 50), False)]
    g.horses[RED][0] = ("track", 3)
    g.horses[GREEN][0] = ("track", (11 - 13) % 52)  # đối thủ đứng ở ô nhảy tới -> bị đá
    jm = next(m for m in g.legal_moves() if m["jump"])
    assert jm["kick"] == GREEN
    g.apply(0, jump=True)
    assert g.horses[RED][0] == ("track", 11) and g.horses[GREEN][0] == ("yard",)
    g = CanguaGame([RED, GREEN])
    # ngựa 0 nhảy vào ô có ngựa mình -> chỉ đi 1 ô; ngựa 1 đang đứng ở cửa chuồng Xanh lá -> nhảy tiếp tới cửa chuồng Vàng (24)
    g.horses[RED][0], g.horses[RED][1] = ("track", 3), ("track", 11)
    g.dice, g.phase = 1, "move"
    assert {(m["horse"], m["to"], m["jump"]) for m in g.legal_moves()} == {
        (0, ("track", 4), False), (1, ("track", 12), False), (1, ("track", 24), True)}
    print("✓ Test 1b: Đổ 1 được chọn nhảy tới cửa chuồng gần nhất")

    # 2. Nhảy qua ngựa khác
    g = CanguaGame([RED, GREEN])
    g.horses[RED][0] = ("track", 2)
    g.horses[GREEN][0] = ("track", (5 - 13) % 52)  # đứng ở track_idx 5 (giữa 2 và 7)
    g.horses[RED][1] = ("track", 4)  # ngựa cùng màu ở giữa
    g.dice, g.phase = 5, "move"
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert 0 in mvs and mvs[0]["to"] == ("track", 7)
    print("✓ Test 2: Được nhảy qua ngựa khác (cùng màu & đối thủ)")

    # 3. Đá ngựa đối thủ về chuồng (cả khi ra quân vào ô xuất quân)
    g = CanguaGame([RED, GREEN])
    g.horses[GREEN][0] = ("track", (0 - 13) % 52)  # Green đứng ngay ô xuất quân Đỏ (idx 0)
    g.dice, g.phase = 6, "move"  # chỉ đổ 6 mới được ra quân
    mv = g.legal_moves()[0]
    assert mv["kind"] == "out" and mv["kick"] == GREEN
    g.apply(0)
    assert g.horses[RED][0] == ("track", 0)
    assert g.horses[GREEN][0] == ("yard",)
    print("✓ Test 3: Đá ngựa đối thủ về chuồng (kể cả khi ra quân)")

    # 4. Cấm dừng ô có ngựa cùng màu (ô xuất quân, đường đua, bậc chuồng)
    g = CanguaGame([RED, GREEN])
    g.horses[RED][0] = ("track", 0)
    g.horses[RED][1] = ("track", 3)
    g.horses[RED][2] = ("home", 4)
    g.horses[RED][3] = ("home", 2)
    g.dice, g.phase = 3, "move"
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert 0 not in mvs  # 0+3=3 bị ngựa 1 chặn
    g.dice = 4
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert 3 not in mvs  # bậc 2 muốn lên bậc 4 bị ngựa 2 chặn
    g.dice = 1
    g.horses[RED][3] = ("yard",)
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert 3 not in mvs  # ra quân vào ô 0 bị ngựa 0 chặn
    print("✓ Test 4: Cấm dừng ô đang có ngựa cùng màu")

    # 5. Không vượt quá cửa chuồng (quãng > 50 không hợp lệ)
    g = CanguaGame([RED, GREEN])
    g.horses[RED][0] = ("track", 48)
    g.dice, g.phase = 4, "move"  # 48+4=52 > 50
    assert g.legal_moves() == []
    assert g.reason_no_move() == "none"
    g.dice = 2  # 48+2=50 đúng cửa chuồng
    assert len(g.legal_moves()) == 1 and g.legal_moves()[0]["to"] == ("track", 50)
    print("✓ Test 5: Không vượt quá cửa chuồng, phải dừng đúng ô 50")

    # 6. Lên chuồng đích: từ cửa chuồng lên bậc d; từ bậc k lên bậc d khi d > k; về đích ở bậc 6 (trống lại)
    g = CanguaGame([RED, GREEN])
    g.horses[RED][0] = ("track", 50)
    g.horses[RED][1] = ("home", 3)
    g.dice, g.phase = 3, "move"
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert 0 not in mvs  # bậc 3 đã có ngựa 1
    assert 1 not in mvs  # d=3 không > k=3
    g.dice = 4
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert mvs[0]["to"] == ("home", 4) and mvs[1]["to"] == ("home", 4)
    g.dice = 6
    mvs = {m["horse"]: m for m in g.legal_moves()}
    assert mvs[0]["kind"] == "finish" and mvs[1]["kind"] == "finish"
    g.apply(0)
    assert g.horses[RED][0] == ("finished",)
    # Bậc 6 trống lại -> ngựa 1 vẫn về đích được ở lượt thưởng do đổ 6!
    assert g.current == RED and g.phase == "roll"
    g.dice, g.phase = 6, "move"
    assert any(m["horse"] == 1 and m["kind"] == "finish" for m in g.legal_moves())
    print("✓ Test 6: Lên chuồng đích đúng số, về đích bậc 6 trống lại, đổ 6 thêm lượt")

    # 7. Đổ lại khi bị ngựa mình chặn (tối đa 3 lần liên tiếp, lần 4 mất lượt) & mất lượt khi không đi được
    g = CanguaGame([RED, GREEN])
    g.horses[RED] = [("yard",), ("track", 0), ("home", 5), ("home", 4)]
    # Đổ 1: ngựa 0 muốn ra ô 0 nhưng bị ngựa 1 chặn; ngựa 1 -> 1 (đi được).
    # Đặt ngựa 1 ở 0 và ngựa 2 ở 1 để ngựa 1 cũng bị chặn khi đổ 1!
    g.horses[RED] = [("yard",), ("track", 0), ("track", 1), ("track", 2)]
    # Đổ 1: 0->0 chặn, 1->1 chặn, 2->2 chặn, 3->3 đi được; chặn luôn 3 bằng cách đặt 3 ở home 5
    g.horses[RED] = [("yard",), ("track", 0), ("track", 1), ("home", 5)]
    # Đổ 1: 0->0 chặn, 1->1 chặn, 2->2 đi được! Đặt 2 ở track 50 và 3 ở home 1 -> đổ 1: 0->0 chặn, 1->1 đi được...
    # Đơn giản: 1 ngựa ở home 5, 1 ở home 4, 1 ở home 3, 1 ở home 2; đổ 5: ngựa 2,3,4 đều muốn lên 5 nhưng bị ngựa 5 chặn!
    g.horses[RED] = [("home", 2), ("home", 3), ("home", 4), ("home", 5)]
    for attempt in range(1, 4):
        g.dice, g.phase = 5, "move"
        assert g.legal_moves() == []
        assert g.reason_no_move() == "blocked_by_own"
        res = g.resolve_no_move()
        assert res == "reroll_blocked" and g.current == RED, f"Lần {attempt} phải được đổ lại"
    # Lần thứ 4 -> mất lượt
    g.dice, g.phase = 5, "move"
    res = g.resolve_no_move()
    assert res == "turn_lost_reroll_limit" and g.current == GREEN
    # Mất lượt bình thường khi mọi ngựa ở chuồng và đổ 3
    g.dice, g.phase = 3, "move"
    assert g.resolve_no_move() == "no_move" and g.current == RED
    print("✓ Test 7: Đổ lại khi bị ngựa mình chặn (giới hạn 3 lần) và mất lượt khi không đi được")

    # 8. Xếp hạng đủ 4 người (người về đủ 4 ngựa không kết thúc ngay khi còn >=2 người; bỏ qua lượt của họ)
    g = CanguaGame([RED, GREEN, YELLOW, BLUE])
    g.horses[RED] = [("finished",), ("finished",), ("finished",), ("home", 5)]
    g.dice, g.phase = 6, "move"
    info = g.apply(3)
    assert info["rankPos"] == 1 and not info["gameOver"]
    assert g.ranks == [RED] and not g.is_over and g.winner == 0
    assert g.current == GREEN  # Đỏ đã xong -> bỏ qua Đỏ ngay cả khi đổ 6
    # Cho Xanh lá, Vàng, Xanh dương mất lượt 1 vòng -> Đỏ phải bị bỏ qua
    for expected_next in (YELLOW, BLUE, GREEN):
        g.dice, g.phase = 2, "move"
        g.resolve_no_move()
        assert g.current == expected_next
    # Tua nhanh phần còn lại -> đủ 4 hạng hợp lệ
    rng_ff = random.Random(42)
    g.fast_forward(1, rng=rng_ff)
    assert g.is_over and g.winner == RED
    assert len(g.ranks) == 4 and set(g.ranks) == set(COLORS)
    print("✓ Test 8: Xếp hạng nhiều người, bỏ qua người đã xong, tua nhanh hợp lệ")

    # 9. Mô phỏng 300 ván 4 bot (Khó vs Vừa vs Dễ vs Dễ) kiểm tra ổn định & tỉ lệ thắng
    rng = random.Random(2026)
    first_place = {RED: 0, GREEN: 0, YELLOW: 0, BLUE: 0}
    levels = {RED: 2, GREEN: 1, YELLOW: 0, BLUE: 0}
    for i in range(300):
        sim = CanguaGame(COLORS)
        # Xoay người đi trước để loại bỏ lợi thế đi đầu khi so sức mạnh bot.
        sim.current = COLORS[i % 4]
        steps = sim.fast_forward(levels, rng=rng, max_steps=10000)
        assert sim.is_over, f"Ván {i} không kết thúc"
        assert len(sim.ranks) == 4 and set(sim.ranks) == set(COLORS)
        assert steps < 10000
        first_place[sim.ranks[0]] += 1

    hard_rate = first_place[RED] / 300 * 100
    med_rate = first_place[GREEN] / 300 * 100
    easy_avg = (first_place[YELLOW] + first_place[BLUE]) / 2 / 300 * 100
    print(
        f"✓ Test 9: Mô phỏng 300 ván 4 bot ổn định! Tỉ lệ về nhất: "
        f"Khó {hard_rate:.1f}% ({first_place[RED]}) | Vừa {med_rate:.1f}% ({first_place[GREEN]}) | "
        f"Dễ (TB) {easy_avg:.1f}% ({first_place[YELLOW]}, {first_place[BLUE]})"
    )
    assert first_place[RED] > first_place[YELLOW] and first_place[RED] > first_place[BLUE], (
        f"Bot Khó ({first_place[RED]}) phải thắng rõ rệt hơn bot Dễ ({first_place[YELLOW]}, {first_place[BLUE]})"
    )
    print("\n===> TẤT CẢ SELF-TEST CỜ CÁ NGỰA ĐỀU ĐẠT! <===")


if __name__ == "__main__":
    # In tiếng Việt cả khi đầu ra không phải UTF-8 (chuyển hướng ra file, cmd Windows), như xiangqi_game.py.
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if "--self-test" in sys.argv:
        self_test()
    else:
        print("Chạy kiểm thử engine: python cangua_game.py --self-test")
