"""Điều phối bot Cờ cá ngựa chạy ở luồng nền, kế thừa ThreadedBotDriver."""

from __future__ import annotations

import logging
import threading
import traceback
from typing import Any

from cangua_game import choose_move
from server.bot_driver import ThreadedBotDriver
from server.game import GameError


class CanguaBotDriver(ThreadedBotDriver):
    """Mỗi bước (đổ xúc xắc / chọn ngựa) chờ ~0,8 giây để người chơi kịp theo dõi."""

    name = "cờ cá ngựa"
    log = logging.getLogger("cangua.bot")
    step_delay: float = 0.8

    def make_input(self) -> Any:
        room = self.room
        return (room.engine.clone(), room.level, room.engine.phase, room.current)

    def compute(self, data: Any, cancel_event: threading.Event) -> Any:
        engine_copy, level, phase, color = data
        if cancel_event.wait(self.step_delay):
            return None
        if phase == "roll":
            return ("roll", color)
        if phase == "move":
            horse, jump = choose_move(engine_copy, level)
            return ("move", color, horse, jump)
        return None

    def apply(self, result: Any):
        if result is None:
            return
        action = result[0]
        try:
            if action == "roll":
                self.room.roll(result[1])
            elif action == "move":
                self.room.move_horse(result[1], result[2], result[3])
        except GameError as exc:
            # Như các bot khác: không để lỗi thoát khỏi callback (bot sẽ treo); _on_done sync() tính lại từ trạng thái mới.
            self.log.warning("Bot cờ cá ngựa đi không hợp lệ: %s", exc)
        except Exception:
            # Lỗi lập trình (vd sai chữ ký hàm): thử lại chỉ lặp lỗi mãi. Dừng bot và báo trong phòng
            # bằng cơ chế _on_error của lớp chung thay vì đứng im không ai biết.
            self._on_error(traceback.format_exc())
