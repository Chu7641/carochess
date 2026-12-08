"""Kiểm thử chế độ đấu người (2–4 người qua LAN) của Cờ cá ngựa."""

from cangua_game import BLUE, GREEN, RED, YELLOW
from server.app import hub
from server.tests.conftest import account, next_msg, receive_until, state_where


def test_cangua_pvp_colors_ready_turns_spectator_and_bad_players(client, monkeypatch):
    p1 = account(client, "cgp_1")
    p2 = account(client, "cgp_2")
    p3 = account(client, "cgp_3")
    p4 = account(client, "cgp_4")

    with client.websocket_connect("/ws", headers=p1) as a:
        receive_until(a, lambda m: m["type"] == "chat_history")

        # players rác -> error, không 500
        for bad in (0, 1, 5, -2, "2", True, False, [], {}, None):
            a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": bad})
            assert next_msg(a)["type"] == "error"

        # 3 người -> Đỏ (1), Xanh lá (2), Vàng (3); 4 người -> cả 4
        a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": 3})
        st3 = state_where(a, lambda r: r["game"] == "cangua" and r["activeColors"] == [RED, GREEN, YELLOW])
        assert st3["waiting"] is True

        a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": 4})
        st4 = state_where(a, lambda r: r["game"] == "cangua" and r["activeColors"] == [RED, GREEN, YELLOW, BLUE])
        assert st4["waiting"] is True

    # 2 người -> Đỏ (1) & Vàng (3)
    with client.websocket_connect("/ws", headers=p1) as a, \
            client.websocket_connect("/ws", headers=p2) as b, \
            client.websocket_connect("/ws", headers=p3) as spec:
        receive_until(a, lambda m: m["type"] == "chat_history")
        receive_until(b, lambda m: m["type"] == "chat_history")
        receive_until(spec, lambda m: m["type"] == "chat_history")

        a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": 2})
        st = state_where(a, lambda r: r["game"] == "cangua")
        code = st["code"]
        assert st["activeColors"] == [RED, YELLOW]
        assert st["you"] == RED and st["waiting"] is True

        # Chưa đủ người -> không đổ được
        a.send_json({"type": "roll"})
        assert next_msg(a)["type"] == "error"

        b.send_json({"type": "join", "room": code})
        st_b = state_where(b, lambda r: not r["waiting"])
        state_where(a, lambda r: not r["waiting"])
        assert st_b["you"] == YELLOW and st_b["started"] is False

        # Đủ người nhưng chưa Sẵn sàng -> không đổ được
        a.send_json({"type": "roll"})
        assert next_msg(a)["type"] == "error"

        # Người thứ 3 vào thành người xem
        spec.send_json({"type": "join", "room": code})
        st_s = state_where(spec, lambda r: r["code"] == code)
        assert st_s["you"] is None
        spec.send_json({"type": "roll"})
        assert next_msg(spec)["type"] == "error"
        spec.send_json({"type": "move_horse", "horse": 0})
        assert next_msg(spec)["type"] == "error"

        # Cả hai Sẵn sàng -> ván bắt đầu, Đỏ đi trước
        a.send_json({"type": "ready"})
        b.send_json({"type": "ready"})
        state_where(b, lambda r: r["started"])
        st = state_where(a, lambda r: r["started"])
        assert st["current"] == RED and st["phase"] == "roll"

        # Sai lượt (Vàng đổ khi đang lượt Đỏ) -> error
        b.send_json({"type": "roll"})
        assert next_msg(b)["type"] == "error"

        # Đỏ đổ ra 2 -> mất lượt, chuyển sang Vàng
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: 1)
        a.send_json({"type": "roll"})
        st = state_where(b, lambda r: r["current"] == YELLOW)
        assert st["phase"] == "roll"


def test_cangua_pvp_timeout_autoplay_and_3_strikes_abandon(client, monkeypatch):
    monkeypatch.setattr("server.game.TURN_SECONDS", 0.5)
    p1 = account(client, "cgt_1")
    p2 = account(client, "cgt_2")
    with client.websocket_connect("/ws", headers=p1) as a, \
            client.websocket_connect("/ws", headers=p2) as b:
        receive_until(a, lambda m: m["type"] == "chat_history")
        receive_until(b, lambda m: m["type"] == "chat_history")

        a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": 2})
        code = state_where(a, lambda r: r["game"] == "cangua")["code"]
        b.send_json({"type": "join", "room": code})
        state_where(a, lambda r: not r["waiting"])
        a.send_json({"type": "ready"})
        b.send_json({"type": "ready"})
        state_where(a, lambda r: r["started"])

        # Ép đổ ra 2 (mất lượt) để kiểm soát luồng lượt nhanh gọn
        monkeypatch.setattr("cangua_game.secrets.randbelow", lambda n: 1)

        # Lượt 1: Đỏ để hết giờ -> máy đi giúp, chuyển sang Vàng
        st = state_where(b, lambda r: r["current"] == YELLOW)
        assert any("hết giờ, máy đi giúp" in line for line in st["log"])
        assert st["abandoned"] == []
        # Vàng tự đổ để quay lại lượt Đỏ (Vàng không bị tính hết giờ)
        b.send_json({"type": "roll"})
        state_where(a, lambda r: r["current"] == RED)

        # Lượt 2: Đỏ để hết giờ lần 2 -> máy đi giúp
        st = state_where(b, lambda r: r["current"] == YELLOW and len(r["log"]) >= 3)
        assert st["abandoned"] == []
        b.send_json({"type": "roll"})
        state_where(a, lambda r: r["current"] == RED)

        # Lượt 3: Đỏ hết giờ lần 3 liên tiếp -> Đỏ bỏ cuộc, Vàng thắng (vì chỉ còn 2 người)
        st = state_where(b, lambda r: r["winner"] != 0)
        assert st["winner"] == YELLOW
        assert RED in st["abandoned"]
        assert st["ranks"] == [YELLOW, RED]


def test_cangua_pvp_3_players_abandon_elo_and_restart(client):
    p1 = account(client, "cg3_1")
    p2 = account(client, "cg3_2")
    p3 = account(client, "cg3_3")

    with client.websocket_connect("/ws", headers=p1) as a, \
            client.websocket_connect("/ws", headers=p2) as b, \
            client.websocket_connect("/ws", headers=p3) as c:
        receive_until(a, lambda m: m["type"] == "chat_history")
        receive_until(b, lambda m: m["type"] == "chat_history")
        receive_until(c, lambda m: m["type"] == "chat_history")

        a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": 3, "turnSeconds": 0})
        code = state_where(a, lambda r: r["game"] == "cangua")["code"]
        b.send_json({"type": "join", "room": code})
        c.send_json({"type": "join", "room": code})
        state_where(a, lambda r: not r["waiting"])

        a.send_json({"type": "ready"})
        b.send_json({"type": "ready"})
        c.send_json({"type": "ready"})
        state_where(a, lambda r: r["started"])

        # Ván mới giữa ván -> error
        a.send_json({"type": "restart"})
        assert next_msg(a)["type"] == "error"

        # Người 3 (Vàng) rời phòng giữa ván -> bị tính bỏ cuộc, ván TIẾP TỤC với Đỏ và Xanh lá,
        # phòng KHÔNG thành waiting!
        c.send_json({"type": "leave"})
        st = state_where(a, lambda r: YELLOW in r["abandoned"])
        assert st["winner"] == 0
        assert st["waiting"] is False

        # Người 2 (Xanh lá) cũng rời phòng -> còn mỗi Đỏ -> ván kết thúc!
        # Thứ tự: Đỏ nhất, Xanh lá nhì (bỏ sau), Vàng bét (bỏ trước)
        b.send_json({"type": "leave"})
        st = state_where(a, lambda r: r["winner"] != 0)
        assert st["winner"] == RED
        assert st["ranks"] == [RED, GREEN, YELLOW]

        # Kiểm tra Elo riêng của cangua đổi đúng theo hạng, tổng biến động ~0, không đụng caro
        me1 = client.get("/api/me", headers=p1).json()
        me2 = client.get("/api/me", headers=p2).json()
        me3 = client.get("/api/me", headers=p3).json()
        e1, e2, e3 = me1["elos"]["cangua"], me2["elos"]["cangua"], me3["elos"]["cangua"]
        assert e1 > 1000 and e2 == 1000 and e3 < 1000
        assert (e1 - 1000) + (e2 - 1000) + (e3 - 1000) == 0
        assert me1["elos"]["caro"] == 1000

        # Kiểm tra không tính Elo 2 lần nếu gọi rate() lại
        hub.rate(hub.rooms[code])
        assert client.get("/api/me", headers=p1).json()["elos"]["cangua"] == e1

        # Bảng xếp hạng /api/leaderboard?game=cangua hoạt động
        lb = client.get("/api/leaderboard?game=cangua", headers=p1).json()
        assert [u["username"] for u in lb["elo"]] == ["cg3_1", "cg3_2", "cg3_3"]

        # Sau khi ván xong: bấm Ván mới -> xoay vòng màu đi trước và yêu cầu Sẵn sàng lại
        a.send_json({"type": "restart"})
        st_new = state_where(a, lambda r: r["winner"] == 0 and not r["started"])
        assert st_new["current"] == GREEN
        assert st_new["abandoned"] == []


def test_cangua_challenge_creates_2p_red_yellow_room(client):
    p1 = account(client, "cgch_1")
    p2 = account(client, "cgch_2")
    with client.websocket_connect("/ws", headers=p1) as a, \
            client.websocket_connect("/ws", headers=p2) as b:
        receive_until(a, lambda m: m["type"] == "chat_history")
        receive_until(b, lambda m: m["type"] == "chat_history")

        a.send_json({"type": "challenge", "to": "cgch_2", "game": "cangua", "turnSeconds": 15})
        ch = receive_until(b, lambda m: m["type"] == "challenge")
        assert ch["game"] == "cangua" and ch["turnSeconds"] == 15

        b.send_json({"type": "challenge_reply", "id": ch["id"], "accept": True})
        st_a = state_where(a, lambda r: r["game"] == "cangua")
        st_b = state_where(b, lambda r: r["game"] == "cangua")
        assert st_a["code"] == st_b["code"]
        assert st_a["activeColors"] == [RED, YELLOW]
        assert st_a["you"] == RED and st_b["you"] == YELLOW
        assert st_a["turnSeconds"] == 15


def test_cangua_pvp_disconnect_unlimited_time_counts_as_abandon(client, monkeypatch):
    """Không giới hạn thời gian mà đối thủ đóng tab/rớt mạng: quá thời gian chờ thì bị tính bỏ cuộc,
    không để ván treo mãi. Vào lại kịp thì không sao."""
    import time

    import server.cangua_room as cangua_room

    p1 = account(client, "cgd_1")
    p2 = account(client, "cgd_2")
    with client.websocket_connect("/ws", headers=p1) as a:
        receive_until(a, lambda m: m["type"] == "chat_history")
        a.send_json({"type": "create", "game": "cangua", "mode": "pvp", "players": 2, "turnSeconds": 0})
        code = state_where(a, lambda r: r["game"] == "cangua")["code"]
        room = hub.rooms[code]

        with client.websocket_connect("/ws", headers=p2) as b:
            receive_until(b, lambda m: m["type"] == "chat_history")
            b.send_json({"type": "join", "room": code})
            state_where(a, lambda r: not r["waiting"])
            a.send_json({"type": "ready"})
            b.send_json({"type": "ready"})
            st = state_where(a, lambda r: r["started"])
            assert st["turnSeconds"] == 0 and st["turnLeft"] is None
        # b đóng tab (mất kết nối, không bấm Rời phòng): chưa quá thời gian chờ thì vẫn giữ ghế.
        state_where(a, lambda r: not r["players"][str(YELLOW)]["online"])
        assert room.check_disconnects(time.monotonic()) is False
        assert room.winner == 0

        # b vào lại kịp -> hết đếm giờ, quá hạn cũng không bị tính.
        with client.websocket_connect("/ws", headers=p2) as b:
            receive_until(b, lambda m: m["type"] == "chat_history")
            b.send_json({"type": "join", "room": code})
            state_where(b, lambda r: r["you"] == YELLOW)
            assert room.check_disconnects(time.monotonic() + 999) is False
            assert room.winner == 0

        # b đi hẳn: vòng đồng hồ của server tự tính bỏ cuộc, Đỏ thắng, Elo được tính.
        monkeypatch.setattr(cangua_room, "DISCONNECT_GRACE", 0.2)
        st = state_where(a, lambda r: r["winner"] != 0)
        assert st["winner"] == RED
        assert YELLOW in st["abandoned"]
        assert any("mất kết nối" in line for line in st["log"])
        assert client.get("/api/me", headers=p1).json()["elos"]["cangua"] > 1000
        assert client.get("/api/me", headers=p2).json()["elos"]["cangua"] < 1000
