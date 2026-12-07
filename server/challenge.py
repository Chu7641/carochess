"""Lời thách đấu giữa hai người đang online: kiểm tra, chống spam, hết hạn (trạng thái trong bộ nhớ)."""

from __future__ import annotations

import secrets
import time
from collections import deque
from typing import Any

from .game import GameError, parse_turn_seconds
from .games import GAMES

TTL = 30           # giây: lời thách tự hết hạn
RATE_LIMIT = 3     # tối đa 3 lời thách ...
RATE_WINDOW = 30.0  # ... mỗi 30 giây, mỗi người

# Trạng thái online, theo thứ tự "bận" giảm dần; một người nhiều tab lấy trạng thái bận nhất.
STATUS_ORDER = ("playing", "waiting", "bot", "watching", "idle")


def status_in(room, token) -> str:
    """Trạng thái của một kết nối: playing = đang ngồi ván đấu người đang diễn ra (không nhận thách được)."""
    if room is None:
        return "idle"
    side = room.side_of(token)
    if side is None:
        return "watching"
    if side in getattr(room, "abandoned", ()):
        return "watching"
    if room.mode == "bot":
        return "bot"
    if room.started and room.winner == 0 and not room.waiting:
        return "playing"
    return "waiting"


class ChallengeStore:
    def __init__(self):
        self.pending: dict[str, dict[str, Any]] = {}
        self.rates: dict[str, deque[float]] = {}

    def check_rate(self, name: str):
        now = time.monotonic()
        q = self.rates.setdefault(name, deque())
        while q and now - q[0] >= RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            raise GameError("Bạn gửi lời thách quá nhanh, chờ một chút.")
        q.append(now)

    def create(self, sender: str, msg: dict, statuses: dict[str, str]) -> dict[str, Any]:
        """statuses: tên -> trạng thái của mọi người đang online."""
        to, game = msg.get("to"), msg.get("game")
        if not isinstance(to, str) or to not in statuses:
            raise GameError("Người này hiện không online.")
        if to == sender:
            raise GameError("Không thể tự thách đấu chính mình.")
        if not isinstance(game, str) or game not in GAMES:
            raise GameError("Trò chơi không hợp lệ.")
        turn = parse_turn_seconds(msg.get("turnSeconds", 30))
        if statuses.get(sender) == "playing":
            raise GameError("Bạn đang trong một ván đấu.")
        if statuses[to] == "playing":
            raise GameError(f"{to} đang trong ván đấu, hãy thử lại sau.")
        if any(c["from"] == sender and c["to"] == to for c in self.pending.values()):
            raise GameError(f"Bạn đã gửi lời thách tới {to}, đang chờ trả lời.")
        self.check_rate(sender)
        cid = secrets.token_hex(6)
        ch = {"id": cid, "from": sender, "to": to, "game": game, "turnSeconds": turn,
              "expires": time.monotonic() + TTL, "timer": None}
        self.pending[cid] = ch
        return ch

    @staticmethod
    def public(ch: dict[str, Any]) -> dict[str, Any]:
        left = max(0.0, ch["expires"] - time.monotonic())
        return {"id": ch["id"], "from": ch["from"], "to": ch["to"], "game": ch["game"],
                "turnSeconds": ch["turnSeconds"], "expiresIn": round(left, 1)}
