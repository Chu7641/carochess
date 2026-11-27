from server.app import hub
from server.tests.conftest import account, receive_until


def wait_type(ws, kind, pred=lambda m: True):
    return receive_until(ws, lambda m: m["type"] == kind and pred(m))


def online_names(ws, pred):
    """Đợi tin online thỏa điều kiện (danh sách được gom gửi sau ~0,5 giây)."""
    return wait_type(ws, "online", lambda m: pred({u["name"]: u for u in m["users"]}))["users"]


def test_online_list_counts_tabs_once_and_shows_status(client):
    a, b = account(client, "onl_an"), account(client, "onl_binh")
    with client.websocket_connect("/ws", headers=a) as wa1, \
            client.websocket_connect("/ws", headers=a) as wa2, \
            client.websocket_connect("/ws", headers=b) as wb:
        users = online_names(wb, lambda u: "onl_an" in u and "onl_binh" in u)
        assert [u["name"] for u in users].count("onl_an") == 1
        assert all(u["status"] == "idle" for u in users)
        # an vào đấu máy -> trạng thái bot
        wa1.send_json({"type": "create", "game": "caro", "mode": "bot", "level": 0})
        online_names(wb, lambda u: u.get("onl_an", {}).get("status") == "bot")
        wa2.close()


def test_challenge_accept_puts_both_in_new_pvp_room(client):
    a, b = account(client, "thach_a"), account(client, "thach_b")
    with client.websocket_connect("/ws", headers=a) as wa, client.websocket_connect("/ws", headers=b) as wb:
        online_names(wa, lambda u: "thach_b" in u)
        wa.send_json({"type": "challenge", "to": "thach_b", "game": "xiangqi", "turnSeconds": 60})
        sent = wait_type(wa, "challenge_sent")
        got = wait_type(wb, "challenge")
        assert got["id"] == sent["id"] and got["from"] == "thach_a" and got["game"] == "xiangqi"
        assert got["turnSeconds"] == 60 and 0 < got["expiresIn"] <= 30
        wb.send_json({"type": "challenge_reply", "id": got["id"], "accept": True})
        ja, jb = wait_type(wa, "joined"), wait_type(wb, "joined")
        assert ja["room"] == jb["room"] and ja["side"] == 1 and jb["side"] == 2
        st = wait_type(wb, "state")["room"]
        assert st["game"] == "xiangqi" and st["mode"] == "pvp" and st["turnSeconds"] == 60
        assert wait_type(wa, "challenge_closed")["reason"] == "accepted"
        # cả hai cùng sẵn sàng -> ván chạy, trạng thái online thành "playing"
        wa.send_json({"type": "ready"})
        wb.send_json({"type": "ready"})
        online_names(wa, lambda u: u["thach_a"]["status"] == "playing" == u["thach_b"]["status"])
        # đang chơi thì không bị thách và không thách được
        c = account(client, "thach_c")
        with client.websocket_connect("/ws", headers=c) as wc:
            online_names(wc, lambda u: "thach_a" in u)
            wc.send_json({"type": "challenge", "to": "thach_a", "game": "caro"})
            assert "đang trong ván đấu" in wait_type(wc, "error")["message"]
            wa.send_json({"type": "challenge", "to": "thach_c", "game": "caro"})
            assert "Bạn đang trong một ván đấu" in wait_type(wa, "error")["message"]


def test_challenge_decline_cancel_expire_offline(client, monkeypatch):
    a, b = account(client, "tc_a"), account(client, "tc_b")
    with client.websocket_connect("/ws", headers=a) as wa, client.websocket_connect("/ws", headers=b) as wb:
        online_names(wa, lambda u: "tc_b" in u)
        # từ chối
        wa.send_json({"type": "challenge", "to": "tc_b", "game": "caro"})
        cid = wait_type(wb, "challenge")["id"]
        wb.send_json({"type": "challenge_reply", "id": cid, "accept": False})
        assert wait_type(wa, "challenge_closed", lambda m: m["id"] == cid)["reason"] == "declined"
        # hủy
        wa.send_json({"type": "challenge", "to": "tc_b", "game": "go"})
        cid = wait_type(wb, "challenge")["id"]
        wa.send_json({"type": "challenge_cancel", "id": cid})
        assert wait_type(wb, "challenge_closed", lambda m: m["id"] == cid)["reason"] == "cancelled"
        # hết hạn: rút thời hạn còn 0,2 giây để bộ hẹn giờ thật của máy chủ chạy
        monkeypatch.setattr("server.app.CHALLENGE_TTL", 0.2)
        wa.send_json({"type": "challenge", "to": "tc_b", "game": "battleship"})
        cid = wait_type(wb, "challenge")["id"]
        assert wait_type(wa, "challenge_closed", lambda m: m["id"] == cid)["reason"] == "expired"
        # trả lời lời thách đã đóng -> lỗi
        wb.send_json({"type": "challenge_reply", "id": cid, "accept": True})
        assert "không còn hiệu lực" in wait_type(wb, "error")["message"]
    # người thách thoát hẳn -> lời thách còn chờ bị đóng "offline"
    hub.challenges.rates.clear()  # tc_a đã gửi 3 lời thách trong 30 giây: bỏ giới hạn chống spam cho phần này
    with client.websocket_connect("/ws", headers=b) as wb:
        with client.websocket_connect("/ws", headers=a) as wa:
            online_names(wa, lambda u: "tc_b" in u)
            wa.send_json({"type": "challenge", "to": "tc_b", "game": "caro"})
            cid = wait_type(wb, "challenge")["id"]
        assert wait_type(wb, "challenge_closed", lambda m: m["id"] == cid)["reason"] == "offline"
    assert not hub.challenges.pending


def test_challenge_rejects_bad_input_and_spam(client):
    a, b = account(client, "spam_a"), account(client, "spam_b")
    with client.websocket_connect("/ws", headers=a) as wa, client.websocket_connect("/ws", headers=b) as wb:
        online_names(wa, lambda u: "spam_b" in u)
        bad = [
            {"to": "spam_a", "game": "caro"},            # tự thách
            {"to": "khong_co", "game": "caro"},          # không online
            {"to": ["spam_b"], "game": "caro"},
            {"to": "spam_b", "game": "minesweeper"},     # không phải trò có phòng
            {"to": "spam_b", "game": {"x": 1}},
            {"to": "spam_b", "game": "caro", "turnSeconds": False},
            {"to": "spam_b", "game": "caro", "turnSeconds": 10},
        ]
        for body in bad:
            wa.send_json({"type": "challenge", **body})
            assert wait_type(wa, "error")["message"], body
        for kind in ("challenge_reply", "challenge_cancel"):
            for cid in (None, 123, ["x"], "khongco"):
                wa.send_json({"type": kind, "id": cid, "accept": True})
                assert "không còn hiệu lực" in wait_type(wa, "error")["message"]
        # trùng lời thách đang chờ
        wa.send_json({"type": "challenge", "to": "spam_b", "game": "caro"})
        cid = wait_type(wb, "challenge")["id"]
        wa.send_json({"type": "challenge", "to": "spam_b", "game": "go"})
        assert "đang chờ trả lời" in wait_type(wa, "error")["message"]
        # chống spam: tối đa 3 lời thách mỗi 30 giây
        for _ in range(2):
            wa.send_json({"type": "challenge_cancel", "id": cid})
            wait_type(wa, "challenge_closed")
            wa.send_json({"type": "challenge", "to": "spam_b", "game": "caro"})
            cid = wait_type(wa, "challenge_sent")["id"]
        wa.send_json({"type": "challenge_cancel", "id": cid})
        wait_type(wa, "challenge_closed")
        wa.send_json({"type": "challenge", "to": "spam_b", "game": "caro"})
        assert "quá nhanh" in wait_type(wa, "error")["message"]
        # kết nối vẫn dùng được
        wa.send_json({"type": "chat", "channel": "lobby", "text": "vẫn ổn"})
        assert wait_type(wa, "chat")["message"]["text"] == "vẫn ổn"
