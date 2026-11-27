"""Kiểm thử tính năng chat sảnh và chat phòng."""

import pytest

from server import chat as chat_mod
from server.app import hub
from server.tests.conftest import account, login, receive_until, state_where


@pytest.fixture(autouse=True)
def reset_chat():
    hub.chat.lobby.clear()
    hub.chat.rooms.clear()
    hub.chat.rates.clear()
    hub.chat._seq = 0


def test_lobby_chat_history_and_broadcast(client):
    a_h = account(client, "chat_a")
    b_h = account(client, "chat_b")
    with client.websocket_connect("/ws", headers=a_h) as a, \
            client.websocket_connect("/ws", headers=b_h) as b:
        hist_a = receive_until(a, lambda m: m["type"] == "chat_history" and m["channel"] == "lobby")
        hist_b = receive_until(b, lambda m: m["type"] == "chat_history" and m["channel"] == "lobby")
        assert hist_a["messages"] == []
        assert hist_b["messages"] == []

        a.send_json({"type": "chat", "channel": "lobby", "text": "Xin chào\ncả nhà"})
        msg_a = receive_until(a, lambda m: m["type"] == "chat" and m["channel"] == "lobby")
        msg_b = receive_until(b, lambda m: m["type"] == "chat" and m["channel"] == "lobby")
        assert msg_a["message"]["name"] == "chat_a"
        assert msg_a["message"]["text"] == "Xin chào cả nhà"
        assert msg_a["message"]["admin"] is False
        assert isinstance(msg_a["message"]["at"], float)
        assert msg_b["message"] == msg_a["message"]


def test_room_chat_isolation_spectator_and_history(client):
    a_h = account(client, "room_a")
    b_h = account(client, "room_b")
    c_h = account(client, "room_c")
    out_h = account(client, "room_out")

    with client.websocket_connect("/ws", headers=a_h) as a, \
            client.websocket_connect("/ws", headers=b_h) as b, \
            client.websocket_connect("/ws", headers=c_h) as c, \
            client.websocket_connect("/ws", headers=out_h) as out:
        receive_until(a, lambda m: m["type"] == "chat_history")
        receive_until(b, lambda m: m["type"] == "chat_history")
        receive_until(c, lambda m: m["type"] == "chat_history")
        receive_until(out, lambda m: m["type"] == "chat_history")

        a.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9})
        code = receive_until(a, lambda m: m["type"] == "chat_history" and m["channel"] == "room")["room"]
        state_where(a, lambda r: True)

        # Tin nhắn trước khi B vào phòng
        a.send_json({"type": "chat", "channel": "room", "text": "Chờ đối thủ"})
        receive_until(a, lambda m: m["type"] == "chat" and m["channel"] == "room")

        # B vào làm người chơi -> nhận chat_history phòng có tin cũ
        b.send_json({"type": "join", "room": code})
        hist_b = receive_until(b, lambda m: m["type"] == "chat_history" and m["channel"] == "room")
        assert hist_b["room"] == code
        assert [m["text"] for m in hist_b["messages"]] == ["Chờ đối thủ"]

        # C vào làm người xem
        c.send_json({"type": "join", "room": code})
        receive_until(c, lambda m: m["type"] == "chat_history" and m["channel"] == "room")

        # B gửi chat phòng -> A (người chơi) và C (người xem) nhận được; out không nhận
        b.send_json({"type": "chat", "channel": "room", "text": "Bắt đầu nhé"})
        got_a = receive_until(a, lambda m: m["type"] == "chat" and m["message"]["text"] == "Bắt đầu nhé")
        got_c = receive_until(c, lambda m: m["type"] == "chat" and m["message"]["text"] == "Bắt đầu nhé")
        assert got_a["room"] == code
        assert got_c["room"] == code

        # Gửi 1 tin lobby cho out để kiểm tra out không hề nhận tin room trước đó
        a.send_json({"type": "chat", "channel": "lobby", "text": "ping"})
        got_out = out.receive_json()
        assert got_out["type"] == "chat"
        assert got_out["channel"] == "lobby"
        assert got_out["message"]["text"] == "ping"


def test_chat_invalid_inputs_and_channels(client):
    h = account(client, "bad_chat")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")

        # Chưa vào phòng mà chat room
        ws.send_json({"type": "chat", "channel": "room", "text": "hello"})
        err = ws.receive_json()
        assert err["type"] == "error"

        # Channel lạ
        ws.send_json({"type": "chat", "channel": "global", "text": "hello"})
        assert ws.receive_json()["type"] == "error"

        # Text rác các kiểu
        for bad in ([], {}, 123, None, "", "   \n\t  ", "a" * 301):
            ws.send_json({"type": "chat", "channel": "lobby", "text": bad})
            res = ws.receive_json()
            assert res["type"] == "error"

        # Kết nối vẫn hoạt động bình thường sau hàng loạt lỗi
        ws.send_json({"type": "chat", "channel": "lobby", "text": "vẫn sống"})
        ok = ws.receive_json()
        assert ok["type"] == "chat"
        assert ok["message"]["text"] == "vẫn sống"


def test_chat_rate_limit(client, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(chat_mod.time, "monotonic", lambda: now[0])

    h = account(client, "spammer")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")

        for i in range(5):
            ws.send_json({"type": "chat", "channel": "lobby", "text": f"tin {i}"})
            assert ws.receive_json()["type"] == "chat"

        # Tin thứ 6 trong vòng 10 giây bị từ chối
        ws.send_json({"type": "chat", "channel": "lobby", "text": "tin 5"})
        err = ws.receive_json()
        assert err["type"] == "error"
        assert "nhanh" in err["message"]

        # Sau 10 giây lại gửi được
        now[0] += 10.1
        ws.send_json({"type": "chat", "channel": "lobby", "text": "tin sau"})
        assert ws.receive_json()["type"] == "chat"


def test_chat_cannot_spoof_name_or_admin(client):
    h = account(client, "real_user")
    admin_h = login(client, "admin", "admin-secret")
    with client.websocket_connect("/ws", headers=h) as ws, \
            client.websocket_connect("/ws", headers=admin_h) as adm:
        receive_until(ws, lambda m: m["type"] == "chat_history")
        receive_until(adm, lambda m: m["type"] == "chat_history")

        ws.send_json({"type": "chat", "channel": "lobby", "text": "hi", "name": "admin", "admin": True})
        msg = ws.receive_json()
        assert msg["message"]["name"] == "real_user"
        assert msg["message"]["admin"] is False

        adm.send_json({"type": "chat", "channel": "lobby", "text": "admin đây"})
        adm_msg = receive_until(adm, lambda m: m["type"] == "chat" and m["message"]["name"] == "admin")
        assert adm_msg["message"]["admin"] is True


def test_chat_history_limits_and_room_cleanup(client, monkeypatch):
    t = [0.0]
    monkeypatch.setattr(chat_mod.time, "monotonic", lambda: t[0])

    h = account(client, "hist_user")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")

        # 105 tin sảnh -> chỉ giữ 100 tin cuối
        for i in range(105):
            t[0] += 3.0
            ws.send_json({"type": "chat", "channel": "lobby", "text": f"L{i}"})
            ws.receive_json()
        assert len(hub.chat.lobby) == 100
        assert hub.chat.lobby[0]["text"] == "L5"
        assert hub.chat.lobby[-1]["text"] == "L104"

        # Tạo phòng và gửi 55 tin phòng -> chỉ giữ 50 tin cuối
        ws.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9})
        code = receive_until(ws, lambda m: m["type"] == "chat_history" and m["channel"] == "room")["room"]
        state_where(ws, lambda r: True)

        for i in range(55):
            t[0] += 3.0
            ws.send_json({"type": "chat", "channel": "room", "text": f"R{i}"})
            receive_until(ws, lambda m: m["type"] == "chat" and m["channel"] == "room")

        room_hist = hub.chat.history("room", code)
        assert len(room_hist) == 50
        assert room_hist[0]["text"] == "R5"
        assert room_hist[-1]["text"] == "R54"

        # Xóa phòng -> xóa luôn lịch sử phòng
        hub.remove(code)
        assert hub.chat.history("room", code) == []


def test_chat_emoji_message(client):
    h = account(client, "emoji_user")
    with client.websocket_connect("/ws", headers=h) as ws:
        receive_until(ws, lambda m: m["type"] == "chat_history")
        ws.send_json({"type": "chat", "channel": "lobby", "text": "👍🔥🎉"})
        res = ws.receive_json()
        assert res["type"] == "chat"
        assert res["message"]["text"] == "👍🔥🎉"


def test_chat_strips_bidi_controls_keeps_zwj_emoji():
    from server.chat import clean_chat_text
    # U+202E (đảo chiều) bị bỏ để không giả mạo được nội dung hiển thị
    assert clean_chat_text("abc\u202edef") == "abcdef"
    # emoji ghép bằng ZWJ (gia đình) và cờ giữ nguyên
    family = "\U0001F468\u200d\U0001F469\u200d\U0001F467"
    assert clean_chat_text(family) == family
    assert clean_chat_text("🇻🇳") == "🇻🇳"
    # chỉ có ký tự điều khiển -> rỗng -> lỗi
    import pytest
    from server.game import GameError
    with pytest.raises(GameError):
        clean_chat_text("\u202e\u2066")
