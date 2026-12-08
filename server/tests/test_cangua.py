"""Kiểm thử máy chủ trò Cờ cá ngựa (cangua_room, cangua_bot, WebSocket)."""

import random
import time

from cangua_game import BLUE, GREEN, RED, YELLOW
from server import cangua_bot
from server.app import hub
from server.tests.conftest import account, next_msg, receive_until, state_where


def test_cangua_create_1_to_3_bots_and_reject_pvp_or_bad_inputs(client):
    h = account(client, "cg_create")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")

        # Chế độ sai -> báo lỗi
        ws.send_json({"type": "create", "game": "cangua", "mode": "invalid"})
        err = next_msg(ws)
        assert err["type"] == "error"

        # Dữ liệu sai kiểu không được 500
        for bad_bots in (0, 4, -1, "2", True, [], {}, None):
            ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": bad_bots, "level": 1})
            assert next_msg(ws)["type"] == "error"
        for bad_lvl in (-1, 5, "hard", False, [], {}, None):
            ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 2, "level": bad_lvl})
            assert next_msg(ws)["type"] == "error"

        # Tạo hợp lệ với 1, 2, 3 bot
        for num_bots in (1, 2, 3):
            ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": num_bots, "level": 1})
            st = state_where(ws, lambda r: r["game"] == "cangua" and len(r["activeColors"]) == num_bots + 1)
            assert st["you"] == RED
            assert st["current"] == RED
            assert st["phase"] == "roll"
            assert st["ranks"] == []
            assert st["winner"] == 0


def test_cangua_roll_move_errors_and_ignore_client_dice(client, monkeypatch):
    monkeypatch.setattr(cangua_bot.CanguaBotDriver, "step_delay", 0.01)
    h = account(client, "cg_play")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")
        ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 1, "level": 0})
        st = state_where(ws, lambda r: r["game"] == "cangua")
        code = st["code"]
        room = hub.rooms[code]

        # Đi ngựa khi chưa đổ xúc xắc -> error
        ws.send_json({"type": "move_horse", "horse": 0})
        assert next_msg(ws)["type"] == "error"

        # Ép máy chủ đổ ra 6 (chỉ 6 mới ra quân) bằng monkeypatch secrets.randbelow -> 5 (+1 = 6),
        # đồng thời client gửi kèm dice=1 phải bị bỏ qua!
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: 5)
        ws.send_json({"type": "roll", "dice": 1})
        st = state_where(ws, lambda r: r["phase"] == "move" and r["dice"] == 6)
        assert st["dice"] == 6
        assert len(st["legalMoves"]) == 4

        # Đổ tiếp khi đang ở phase move -> error
        ws.send_json({"type": "roll"})
        assert next_msg(ws)["type"] == "error"

        # Horse rác -> error, kết nối vẫn sống
        for bad_h in ("0", -1, 4, 7, True, [], {}, None):
            ws.send_json({"type": "move_horse", "horse": bad_h})
            assert next_msg(ws)["type"] == "error"

        # Chọn ngựa 0 hợp lệ -> ra quân tại (6, 1); đổ 6 nên Đỏ được đổ thêm lượt
        ws.send_json({"type": "move_horse", "horse": 0})
        st = state_where(ws, lambda r: r["current"] == RED and r["phase"] == "roll" and r["moves"] >= 1)
        assert st["horses"]["1"][0]["kind"] == "track"
        assert st["horses"]["1"][0]["dist"] == 0
        assert room.winner == 0


def test_cangua_bot_chain_and_restart_while_thinking(client, monkeypatch):
    monkeypatch.setattr(cangua_bot.CanguaBotDriver, "step_delay", 0.05)
    h = account(client, "cg_bot_chain")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")
        ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 3, "level": 1})
        st = state_where(ws, lambda r: r["game"] == "cangua")
        code = st["code"]

        # Đổ 2 để người chơi mất lượt -> cả 3 bot (2, 3, 4) lần lượt tự đi không treo
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: 1)  # ra 2
        ws.send_json({"type": "roll"})
        # Đợi lượt quay lại Đỏ sau khi 3 bot đi xong
        st = state_where(ws, lambda r: r["current"] == RED and r["phase"] == "roll" and len(r["log"]) >= 4)
        assert st["current"] == RED

        # Cho bot delay lớn hơn rồi bấm restart khi bot đang nghĩ -> không treo, không áp kết quả cũ
        monkeypatch.setattr(cangua_bot.CanguaBotDriver, "step_delay", 0.5)
        ws.send_json({"type": "roll"})
        state_where(ws, lambda r: r["current"] != RED)
        ws.send_json({"type": "restart"})
        st = state_where(ws, lambda r: r["current"] == RED and r["moves"] == 0 and r["log"] == [])
        assert st["winner"] == 0 and st["ranks"] == []
        time.sleep(0.15)
        assert hub.rooms[code].current == RED
        assert hub.rooms[code].log == []


def test_cangua_early_finish_and_bot_fast_forward(client, monkeypatch):
    monkeypatch.setattr(cangua_bot.CanguaBotDriver, "step_delay", 0.01)
    h = account(client, "cg_rank")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")
        ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 3, "level": 1})
        st = state_where(ws, lambda r: r["game"] == "cangua")
        code = st["code"]
        room = hub.rooms[code]

        # Dựng trạng thái Đỏ sắp đưa ngựa cuối về đích (3 ngựa đã đích, ngựa 3 ở bậc 5)
        room.engine.horses[RED] = [("finished",), ("finished",), ("finished",), ("home", 5)]
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: 5)  # đổ ra 6
        ws.send_json({"type": "roll"})
        state_where(ws, lambda r: r["phase"] == "move" and r["dice"] == 6)

        # Khôi phục random thật để fast_forward không bị kẹt với số 6 cố định
        rng = random.Random(123)
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: rng.randrange(n))

        # Đi ngựa cuối -> Đỏ về nhất, 3 người còn lại đều là bot -> tự tua nhanh kết thúc ngay!
        ws.send_json({"type": "move_horse", "horse": 3})
        st = state_where(ws, lambda r: r["winner"] != 0)
        assert st["winner"] == RED
        assert st["ranks"][0] == RED
        assert len(st["ranks"]) == 4 and set(st["ranks"]) == {RED, GREEN, YELLOW, BLUE}
        assert any("Tua nhanh" in line for line in st["log"])


def test_cangua_bot_finishes_first_game_continues_for_human(client, monkeypatch):
    monkeypatch.setattr(cangua_bot.CanguaBotDriver, "step_delay", 0.01)
    h = account(client, "cg_cont")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")
        ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 2, "level": 1})
        st = state_where(ws, lambda r: r["game"] == "cangua")
        room = hub.rooms[st["code"]]

        # Bot Xanh lá (2) sắp về đủ 4 ngựa, còn Đỏ (người) và Vàng (bot) chưa xong -> ván KHÔNG kết thúc
        room.engine.horses[GREEN] = [("finished",), ("finished",), ("finished",), ("home", 5)]
        room.engine.current = GREEN
        room.engine.phase = "move"
        room.engine.dice = 6
        room.current = GREEN
        room.move_horse(GREEN, 3)

        assert room.engine.ranks == [GREEN]
        assert room.winner == 0  # Còn >= 2 người chưa xong (Đỏ + Vàng)
        assert room.current == YELLOW  # Bỏ qua Xanh lá, sang Vàng


def test_cangua_info_endpoint_has_levels(client):
    h = account(client, "cg_info")
    info = client.get("/api/info", headers=h).json()
    assert "canguaLevels" in info
    assert [lvl["name"] for lvl in info["canguaLevels"]] == ["Dễ", "Vừa", "Khó"]


def test_cangua_bot_really_moves_a_horse(client, monkeypatch):
    """Bot phải ĐI được ngựa, không chỉ đổ xúc xắc (lỗi bot gọi move_horse sai chữ ký chỉ hiện trong log nền)."""
    monkeypatch.setattr(cangua_bot.CanguaBotDriver, "step_delay", 0.01)
    rolls = iter([5, 2] + [2] * 50)  # người: 3 (không ra được, mất lượt); bot: 6 (ra quân) rồi 3...
    monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: next(rolls, 2))
    h = account(client, "cg_botmove")
    with client.websocket_connect("/ws", headers=h) as ws:
        ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 1, "level": 1})
        state_where(ws, lambda r: r["game"] == "cangua")
        rolls = iter([2, 5, 2] + [2] * 50)  # người đổ 3 -> mất lượt; bot đổ 6 -> ra quân, rồi đổ 3
        code = next(c for c, r in hub.rooms.items() if getattr(r, "game_type", "") == "cangua")
        room, bot = hub.rooms[code], hub.bots[code]
        ws.send_json({"type": "roll"})
        # Chờ tối đa 5 giây (không chờ tin WebSocket vô hạn: bot lỗi thì không có tin nào để chờ).
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not bot.failed:
            if any(p[0] == "track" for p in room.engine.horses[GREEN]):
                break
            time.sleep(0.05)
        assert not bot.failed, "bot gặp lỗi khi đi ngựa"
        assert any(p[0] == "track" for p in room.engine.horses[GREEN]), "bot không đi được ngựa nào"


def test_cangua_human_jump_over_websocket(client, monkeypatch):
    h = account(client, "cg_jump")
    with client.websocket_connect("/ws", headers=h) as ws:
        ws.send_json({"type": "create", "game": "cangua", "mode": "bot", "bots": 1, "level": 0})
        st = state_where(ws, lambda r: r["game"] == "cangua")
        room = hub.rooms[st["code"]]
        room.engine.horses[RED][0] = ("track", 3)  # cửa chuồng gần nhất phía trước: quãng 11
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: 0)  # đổ 1
        ws.send_json({"type": "roll"})
        st = state_where(ws, lambda r: r["phase"] == "move" and r["dice"] == 1)
        assert any(m["jump"] for m in st["legalMoves"])
        ws.send_json({"type": "move_horse", "horse": 0, "jump": "co"})  # sai kiểu -> lỗi
        assert next_msg(ws)["type"] == "error"
        ws.send_json({"type": "move_horse", "horse": 0, "jump": True})
        st = state_where(ws, lambda r: r["horses"][str(RED)][0].get("dist") == 11)
        assert any("nhảy" in line for line in st["log"])


def test_cangua_pvp_timeout_autoplay_with_legal_moves(client):
    """Hết giờ khi CÓ nước đi: máy đi giúp bằng bot (choose_move trả (ngựa, nhảy))."""
    from server.cangua_room import CanguaRoom
    room = CanguaRoom("TOUT", "pvp", players=2)
    room.started = True
    room.engine.horses[RED][0] = ("track", 3)
    room.engine.dice, room.engine.phase = 4, "move"
    room.timeout()
    assert room.engine.horses[RED][0] == ("track", 7)
    assert room.current == YELLOW
