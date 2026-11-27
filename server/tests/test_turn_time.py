"""Kiểm thử tùy chọn thời gian mỗi lượt (turnSeconds) cho phòng đấu người."""

from caro_game import EMPTY, X
from server.app import hub
from server.tests.conftest import account, receive_until, start, state_where, next_msg


def test_turn_time_default_30(client):
    an = account(client, "tt_def_a")
    with client.websocket_connect("/ws", headers=an) as a:
        a.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9})
        room = state_where(a, lambda r: r["code"] != "")
        assert room["turnSeconds"] == 30

        rooms = client.get("/api/rooms", headers=an).json()
        assert rooms[0]["turnSeconds"] == 30


def test_turn_time_15_seconds_and_timeout(client):
    an = account(client, "tt_15_a")
    binh = account(client, "tt_15_b")
    with client.websocket_connect("/ws", headers=an) as a, \
            client.websocket_connect("/ws", headers=binh) as b:
        a.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9, "turnSeconds": 15})
        code = receive_until(a, lambda m: m["type"] == "joined")["room"]
        b.send_json({"type": "join", "room": code})
        state_where(a, lambda r: not r["waiting"])

        room = start(a, b)
        assert room["turnSeconds"] == 15
        assert 0 < room["turnLeft"] <= 15

        a.send_json({"type": "move", "r": 4, "c": 4})
        state_where(b, lambda r: r["moves"] == 1)

        # Đẩy deadline về quá khứ 16 giây để clock_loop (0.5s) xử hết giờ -> binh (O) thua
        hub.rooms[code].turn_deadline -= 16.0
        room = state_where(a, lambda r: r["winner"] != EMPTY)
        assert room["winner"] == X
        assert room["turnLeft"] is None
        assert "hết thời gian" in room["notice"]


def test_turn_time_unlimited_zero_never_times_out(client):
    an = account(client, "tt_0_a")
    binh = account(client, "tt_0_b")
    for payload in (
        {"type": "create", "mode": "pvp", "rows": 9, "cols": 9, "turnSeconds": 0},
        {"type": "create", "game": "go", "mode": "pvp", "size": 9, "turnSeconds": 0},
        {"type": "create", "game": "xiangqi", "mode": "pvp", "side": 1, "turnSeconds": 0},
        {"type": "create", "game": "battleship", "mode": "pvp", "side": 1, "turnSeconds": 0},
    ):
        with client.websocket_connect("/ws", headers=an) as a, \
                client.websocket_connect("/ws", headers=binh) as b:
            a.send_json(payload)
            code = receive_until(a, lambda m: m["type"] == "joined")["room"]
            b.send_json({"type": "join", "room": code})
            state_where(a, lambda r: not r["waiting"])

            if payload.get("game") != "battleship":
                room = start(a, b)
            else:
                a.send_json({"type": "place_ships", "random": True})
                b.send_json({"type": "place_ships", "random": True})
                room = state_where(a, lambda r: r["phase"] == "playing")

            assert room["turnSeconds"] == 0
            assert room["turnLeft"] is None
            assert hub.rooms[code].turn_deadline is None
            hub.check_clocks()
            assert hub.rooms[code].winner == EMPTY


def test_turn_time_invalid_values_rejected(client):
    an = account(client, "tt_bad")
    with client.websocket_connect("/ws", headers=an) as a:
        receive_until(a, lambda m: m["type"] == "chat_history")
        for bad in ([], {}, None, "30", True, False, 10, -5, 999):
            a.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9, "turnSeconds": bad})
            err = next_msg(a)
            assert err["type"] == "error"

        # Kết nối vẫn hoạt động sau khi gửi dữ liệu sai
        a.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9, "turnSeconds": 60})
        room = state_where(a, lambda r: r["code"] != "")
        assert room["turnSeconds"] == 60


def test_turn_time_ignored_for_bot_mode(client):
    an = account(client, "tt_bot")
    with client.websocket_connect("/ws", headers=an) as a:
        a.send_json({"type": "create", "mode": "bot", "level": 0, "rows": 9, "cols": 9, "turnSeconds": 15})
        room = state_where(a, lambda r: r["code"] != "")
        assert room["turnLeft"] is None
