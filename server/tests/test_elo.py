from contextlib import closing
"""Kiểm thử Elo riêng cho từng trò đối kháng (caro, go, xiangqi, battleship)."""

import sqlite3
from pathlib import Path

from server import auth
from server.tests.conftest import account, login, receive_until, start, state_where, user_id


def test_per_game_elo_isolation_and_me(client):
    an = account(client, "elo_an")
    binh = account(client, "elo_binh")

    # /api/me ban đầu có đủ 4 trò = 1000 và elo = 1000
    me_an = client.get("/api/me", headers=an).json()
    assert me_an["elo"] == 1000
    assert me_an["elos"] == {"caro": 1000, "go": 1000, "xiangqi": 1000, "battleship": 1000}

    # Chơi 1 ván caro: An thắng (binh bỏ ván)
    with client.websocket_connect("/ws", headers=an) as a, \
            client.websocket_connect("/ws", headers=binh) as b:
        a.send_json({"type": "create", "mode": "pvp", "rows": 9, "cols": 9})
        code = receive_until(a, lambda m: m["type"] == "joined")["room"]
        b.send_json({"type": "join", "room": code})
        state_where(a, lambda r: not r["waiting"])
        start(a, b)
        a.send_json({"type": "move", "r": 4, "c": 4})
        state_where(a, lambda r: r["moves"] == 1)
        b.send_json({"type": "restart"})
        room = state_where(a, lambda r: r["moves"] == 0)
        # Sau restart hai bên đổi ghế: An sang ghế "2" (1016), Binh sang ghế "1" (984)
        assert room["players"]["2"]["elo"] == 1016
        assert room["players"]["1"]["elo"] == 984

    # Elo caro đổi, các trò khác vẫn 1000; /api/me elo = max = 1016 (an) / 1000 (binh)
    me_an = client.get("/api/me", headers=an).json()
    me_binh = client.get("/api/me", headers=binh).json()
    assert me_an["elos"] == {"caro": 1016, "go": 1000, "xiangqi": 1000, "battleship": 1000}
    assert me_an["elo"] == 1016
    assert me_binh["elos"] == {"caro": 984, "go": 1000, "xiangqi": 1000, "battleship": 1000}
    assert me_binh["elo"] == 1000

    # Vào phòng Cờ tướng -> Seat.elo trong snapshot là 1000 (không lấy elo 1016 của Caro)
    with client.websocket_connect("/ws", headers=an) as a:
        a.send_json({"type": "create", "game": "xiangqi", "mode": "pvp", "side": 1})
        xq_room = state_where(a, lambda r: r["game"] == "xiangqi")
        assert xq_room["players"]["1"]["elo"] == 1000


def test_elo_migration_from_old_db_is_idempotent(tmp_path, monkeypatch):
    db_path = tmp_path / "old.db"
    monkeypatch.setenv("CARO_DB", str(db_path))
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin-secret")

    # Dựng DB kiểu cũ không có bảng elo_ratings
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL,
                approved INTEGER NOT NULL DEFAULT 1,
                elo INTEGER NOT NULL DEFAULT 1000
            );
            CREATE TABLE sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires REAL NOT NULL
            );
        """)
        db.execute(
            "INSERT INTO users (id, username, password, approved, elo, created) VALUES (1, 'pro', 'x', 1, 1120, 0)"
        )
        db.execute(
            "INSERT INTO users (id, username, password, approved, elo, created) VALUES (2, 'newbie', 'x', 1, 1000, 0)"
        )
        db.commit()

    auth.init()
    # Chạy lần 2 không nhân đôi và không lỗi
    auth.init()

    with closing(sqlite3.connect(db_path)) as db, db:
        pro_rows = db.execute("SELECT game, elo, games FROM elo_ratings WHERE user_id = 1").fetchall()
        newbie_rows = db.execute("SELECT game, elo FROM elo_ratings WHERE user_id = 2").fetchall()

    assert len(pro_rows) == 4
    assert {r[0]: r[1] for r in pro_rows} == {g: 1120 for g in auth.ELO_GAMES}
    assert newbie_rows == []


def test_leaderboard_by_game_and_invalid_game(client):
    an = account(client, "lb_an")
    binh = account(client, "lb_binh")
    other = account(client, "lb_other")

    # Chỉ đấu Go
    res = auth.record_game("lb_an", "lb_binh", 1.0, game="go")
    assert res == (1016, 984, 16)

    go_lb = client.get("/api/leaderboard?game=go", headers=an).json()
    assert [u["username"] for u in go_lb["elo"]] == ["lb_an", "lb_binh"]
    assert go_lb["me"] == {"rank": 1, "elo": 1016}

    # Người chưa đấu Go -> me là None trên bảng Go
    other_go = client.get("/api/leaderboard?game=go", headers=other).json()
    assert other_go["me"] is None

    # Bảng Caro chưa có ai đấu
    caro_lb = client.get("/api/leaderboard?game=caro", headers=an).json()
    assert caro_lb["elo"] == []
    assert caro_lb["me"] is None

    # Tên trò sai -> 400
    bad = client.get("/api/leaderboard?game=chess", headers=an)
    assert bad.status_code == 400


def test_reset_elo_and_delete_user_clean_elo_ratings(client):
    an = account(client, "rst_an")
    account(client, "rst_binh")
    admin = login(client, "admin", "admin-secret")

    auth.record_game("rst_an", "rst_binh", 1.0, game="caro")
    auth.record_game("rst_an", "rst_binh", 0.0, game="xiangqi")

    # /api/admin/users có trường elos
    users = client.get("/api/admin/users", headers=admin).json()
    an_info = next(u for u in users if u["username"] == "rst_an")
    assert an_info["elos"] == {"caro": 1016, "go": 1000, "xiangqi": 984, "battleship": 1000}

    # Reset elo đưa mọi trò về 1000
    uid_an = user_id(client, admin, "rst_an")
    res = client.post(f"/api/admin/users/{uid_an}/reset-elo", headers=admin)
    assert res.status_code == 200
    assert client.get("/api/me", headers=an).json()["elos"] == {
        "caro": 1000, "go": 1000, "xiangqi": 1000, "battleship": 1000
    }

    # Xóa tài khoản -> xóa luôn dòng trong elo_ratings
    uid_binh = user_id(client, admin, "rst_binh")
    del_res = client.post(f"/api/admin/users/{uid_binh}/delete", headers=admin)
    assert del_res.status_code == 200
    with closing(sqlite3.connect(Path(auth.os.environ["CARO_DB"]))) as db, db:
        leftover = db.execute("SELECT COUNT(*) FROM elo_ratings WHERE user_id = ?", (uid_binh,)).fetchone()[0]
    assert leftover == 0
