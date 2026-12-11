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
    """Mỗi bước (đổ xúc xắc / chọn ngựa) chờ ~0,8 giây để người chơi kịp theo dõi.
    Bước ngay sau một lần đổ (đi ngựa, hoặc lượt sau khi đổ không đi được) chờ lâu hơn
    để xúc xắc 3D trên giao diện lăn xong rồi mới đi / chuyển lượt."""

    name = "cờ cá ngựa"
    log = logging.getLogger("cangua.bot")
    step_delay: float = 0.8
    after_roll_factor: float = 2.75  # 0,8 x 2,75 = 2,2 giây: vừa đổ xong, chờ xúc xắc dừng rồi mới đi ngựa
    no_move_factor: float = 3.25  # 0,8 x 3,25 = 2,6 giây: đổ ra không đi được, để mọi người kịp thấy số rồi mới đổ tiếp

    def make_input(self) -> Any:
        room = self.room
        engine = room.engine
        # Có số chưa dùng = bước trước là một lần đổ (vừa đổ xong, hoặc đổ ra không đi được).
        after_roll = engine.dice is not None and not engine.dice_used
        if not after_roll:
            factor = 1.0
        elif engine.phase == "roll":
            factor = self.no_move_factor  # số chưa dùng mà đã sang bước đổ = vừa đổ ra không đi được
        else:
            factor = self.after_roll_factor
        return (engine.clone(), room.level, engine.phase, room.current, factor)

    def compute(self, data: Any, cancel_event: threading.Event) -> Any:
        engine_copy, level, phase, color, factor = data
        delay = self.step_delay * factor
        if cancel_event.wait(delay):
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
