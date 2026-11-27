"""Lưu trữ và kiểm tra hợp lệ tin nhắn chat trong bộ nhớ máy chủ (sảnh + phòng)."""

from __future__ import annotations

import time
import unicodedata
from collections import deque
from typing import Any

from .game import GameError

LOBBY_LIMIT = 100
ROOM_LIMIT = 50
MAX_LEN = 300
# Ký tự điều khiển hướng chữ (Cf): dùng được để đảo ngược hiển thị, giả mạo nội dung tin -> bỏ.
# Các Cf khác (ZWJ U+200D, tag cờ...) giữ lại để emoji ghép không hỏng.
BIDI_CONTROLS = set("؜‎‏‪‫‬‭‮⁦⁧⁨⁩")
RATE_LIMIT = 5
RATE_WINDOW = 10.0


def clean_chat_text(raw: Any) -> str:
    """Chuẩn hóa nội dung chat: chỉ nhận str, bỏ ký tự điều khiển, giới hạn 1..300 ký tự."""
    if not isinstance(raw, str):
        raise GameError("Nội dung tin nhắn không hợp lệ.")
    # Thay xuống dòng bằng dấu cách trước khi lọc ký tự điều khiển.
    text = raw.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    # Chỉ bỏ ký tự điều khiển Cc (giữ Cf như ZWJ để không hỏng emoji ghép).
    text = "".join(ch for ch in text
                   if unicodedata.category(ch) != "Cc" and ch not in BIDI_CONTROLS).strip()
    if not text:
        raise GameError("Tin nhắn không được để trống.")
    if len(text) > MAX_LEN:
        raise GameError(f"Tin nhắn tối đa {MAX_LEN} ký tự.")
    return text


class ChatStore:
    """Bộ nhớ chat tạm thời cho sảnh chung và từng phòng chơi."""

    def __init__(self):
        self.lobby: deque[dict[str, Any]] = deque(maxlen=LOBBY_LIMIT)
        self.rooms: dict[str, deque[dict[str, Any]]] = {}
        self.rates: dict[str, deque[float]] = {}
        self._seq = 0

    def check_rate(self, username: str):
        now = time.monotonic()
        q = self.rates.setdefault(username, deque())
        while q and now - q[0] >= RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            raise GameError("Bạn gửi tin quá nhanh, chờ một chút.")
        q.append(now)

    def add_message(
        self,
        channel: Any,
        room_code: str | None,
        username: str,
        is_admin: bool,
        raw_text: Any,
    ) -> dict[str, Any]:
        if not isinstance(channel, str) or channel not in ("lobby", "room"):
            raise GameError("Kênh chat không hợp lệ.")
        if channel == "room" and not room_code:
            raise GameError("Bạn chưa vào phòng nào.")
        text = clean_chat_text(raw_text)
        self.check_rate(username)
        self._seq += 1
        entry = {
            "id": self._seq,
            "name": username,
            "text": text,
            "at": time.time(),
            "admin": is_admin,
        }
        if channel == "lobby":
            self.lobby.append(entry)
        else:
            self.rooms.setdefault(room_code, deque(maxlen=ROOM_LIMIT)).append(entry)
        return entry

    def history(self, channel: str, room_code: str | None = None) -> list[dict[str, Any]]:
        if channel == "lobby":
            return list(self.lobby)
        if not room_code:
            return []
        return list(self.rooms.get(room_code, ()))

    def drop_room(self, room_code: str):
        self.rooms.pop(room_code, None)
