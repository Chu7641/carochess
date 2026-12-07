"""Tài khoản người dùng trong SQLite. Mật khẩu băm bằng scrypt, phiên đăng nhập lưu bằng token."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SESSION_SECONDS = 30 * 24 * 3600
USERNAME_RE = re.compile(r"[A-Za-z0-9_]{3,20}")


class AuthError(Exception):
    """Lỗi đăng nhập/đăng ký; câu tiếng Việt gửi nguyên văn cho client."""


def load_env(path=ROOT / ".env"):
    """Đọc KEY=VALUE từ .env; biến đã có trong môi trường được ưu tiên."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.strip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _db():
    path = Path(os.environ.get("CARO_DB", ROOT / "data" / "caro.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def _hash(password, salt=None):
    salt = salt or os.urandom(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${key.hex()}"


def _verify(password, stored):
    _, salt, _ = stored.split("$")
    return hmac.compare_digest(_hash(password, bytes.fromhex(salt)), stored)


START_ELO = 1000
ELO_K = 32  # điểm tối đa một ván; hai người ngang elo: thắng +16, thua -16
ELO_GAMES = ("caro", "go", "xiangqi", "battleship", "cangua")


def _elos_for_user(db, user_id):
    elos = {g: START_ELO for g in ELO_GAMES}
    for row in db.execute("SELECT game, elo FROM elo_ratings WHERE user_id = ?", (user_id,)):
        if row["game"] in elos:
            elos[row["game"]] = row["elo"]
    return elos


def _public(row, elos=None):
    if elos is None:
        elos = {g: START_ELO for g in ELO_GAMES}
    # Cột users.elo được giữ lại để tương thích DB cũ, không còn sử dụng nữa;
    # trường "elo" trả về cho client là điểm cao nhất trong 4 trò.
    return {"id": row["id"], "username": row["username"], "isAdmin": bool(row["is_admin"]),
            "elo": max(elos.values()), "elos": elos}


def _write(sql, *args):
    """Chạy một câu lệnh ghi; trả số dòng bị ảnh hưởng."""
    with closing(_db()) as db, db:
        return db.execute(sql, args).rowcount


def init():
    """Tạo bảng và tài khoản admin khai báo trong .env (nếu chưa có)."""
    username = os.environ.get("ADMIN_USERNAME", "").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not username or not password:
        raise RuntimeError("Thiếu ADMIN_USERNAME / ADMIN_PASSWORD trong file .env (xem .env.example).")
    with closing(_db()) as db, db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL,
                approved INTEGER NOT NULL DEFAULT 1,
                elo INTEGER NOT NULL DEFAULT 1000
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS solo_scores (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                game TEXT NOT NULL,
                level TEXT NOT NULL,
                ms INTEGER NOT NULL,
                finished REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_solo_scores_game_level_ms ON solo_scores(game, level, ms);
            CREATE TABLE IF NOT EXISTS elo_ratings (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                game TEXT NOT NULL,
                elo INTEGER NOT NULL DEFAULT 1000,
                games INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, game)
            );
        """)
        # Chuyển dữ liệu cũ từ mines_scores và sudoku_scores nếu còn tồn tại
        if "mines_scores" in tables:
            db.execute("""
                INSERT INTO solo_scores (user_id, game, level, ms, finished)
                SELECT user_id, 'minesweeper', level, ms, finished FROM mines_scores
            """)
            db.execute("DROP TABLE mines_scores")
        if "sudoku_scores" in tables:
            db.execute("""
                INSERT INTO solo_scores (user_id, game, level, ms, finished)
                SELECT user_id, 'sudoku', level, ms, finished FROM sudoku_scores
            """)
            db.execute("DROP TABLE sudoku_scores")
        # Database từ bản cũ: thêm cột mới. Người dùng cũ coi như đã duyệt, elo khởi điểm.
        existing = [col["name"] for col in db.execute("PRAGMA table_info(users)")]
        for column, ddl in (("approved", "INTEGER NOT NULL DEFAULT 1"),
                            ("elo", f"INTEGER NOT NULL DEFAULT {START_ELO}")):
            if column not in existing:
                db.execute(f"ALTER TABLE users ADD COLUMN {column} {ddl}")
        # Chuyển users.elo (từ bản dùng chung 1 elo) sang elo_ratings cho cả 4 trò, đúng một lần.
        # Đánh dấu bằng PRAGMA user_version trong CÙNG transaction với việc chép: executescript ở trên
        # đã commit bảng rỗng, nên nếu dựa vào "bảng vừa tạo" mà lỗi giữa chừng thì lần sau sẽ không chuyển lại.
        if db.execute("PRAGMA user_version").fetchone()[0] < 1:
            if db.execute("SELECT 1 FROM elo_ratings LIMIT 1").fetchone() is None:
                old_users = db.execute("SELECT id, elo FROM users WHERE elo != ?", (START_ELO,)).fetchall()
                for u in old_users:
                    for g in ELO_GAMES:
                        db.execute(
                            "INSERT INTO elo_ratings (user_id, game, elo, games) VALUES (?, ?, ?, 0)",
                            (u["id"], g, u["elo"]),
                        )
            db.execute("PRAGMA user_version = 1")
        if not db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            db.execute("INSERT INTO users (username, password, is_admin, created) VALUES (?, ?, 1, ?)",
                       (username, _hash(password), time.time()))


def _check_password(password):
    if not 6 <= len(password) <= 128:
        raise AuthError("Mật khẩu phải từ 6 đến 128 ký tự.")


def change_password(user_id, current, new, keep_token):
    """Người dùng tự đổi mật khẩu; đăng xuất mọi phiên khác, giữ phiên đang dùng."""
    new = str(new or "")
    _check_password(new)
    with closing(_db()) as db, db:
        row = db.execute("SELECT password FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not _verify(str(current or ""), row["password"]):
            raise AuthError("Mật khẩu hiện tại không đúng.")
        db.execute("UPDATE users SET password = ? WHERE id = ?", (_hash(new), user_id))
        db.execute("DELETE FROM sessions WHERE user_id = ? AND token != ?", (user_id, keep_token))


def _insert_user(username, password, approved, is_admin=False):
    username = str(username or "").strip()
    password = str(password or "")
    if not USERNAME_RE.fullmatch(username):
        raise AuthError("Tên đăng nhập gồm 3–20 ký tự: chữ không dấu, số hoặc dấu _.")
    _check_password(password)
    try:
        with closing(_db()) as db, db:
            db.execute("INSERT INTO users (username, password, created, approved, is_admin) VALUES (?, ?, ?, ?, ?)",
                       (username, _hash(password), time.time(), int(approved), int(is_admin)))
    except sqlite3.IntegrityError as exc:
        raise AuthError("Tên đăng nhập đã có người dùng.") from exc


def register(username, password):
    """Tạo tài khoản chờ duyệt; chỉ đăng nhập được sau khi admin phê duyệt."""
    _insert_user(username, password, approved=False)


def create_user(username, password=None, is_admin=False):
    """Admin tạo tài khoản đã duyệt sẵn. Không nhập mật khẩu thì sinh ngẫu nhiên; trả mật khẩu cho admin."""
    if not password:
        password = secrets.token_urlsafe(8)
    _insert_user(username, password, approved=True, is_admin=is_admin)
    return password


def login(username, password):
    """Trả (token, user). Sai tên hoặc mật khẩu đều báo cùng một câu."""
    with closing(_db()) as db, db:
        row = db.execute("SELECT * FROM users WHERE username = ?",
                         (str(username or "").strip(),)).fetchone()
        if row is None or not _verify(str(password or ""), row["password"]):
            raise AuthError("Sai tên đăng nhập hoặc mật khẩu.")
        if not row["approved"]:
            raise AuthError("Tài khoản đang chờ admin phê duyệt.")
        token = secrets.token_urlsafe(32)
        now = time.time()
        db.execute("DELETE FROM sessions WHERE expires < ?", (now,))
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token, row["id"], now + SESSION_SECONDS))
        elos = _elos_for_user(db, row["id"])
    return token, _public(row, elos)


def user_for(token):
    if not token:
        return None
    with closing(_db()) as db:
        row = db.execute("SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id "
                         "WHERE token = ? AND expires > ?", (token, time.time())).fetchone()
        if row is None:
            return None
        elos = _elos_for_user(db, row["id"])
    return _public(row, elos)


def logout(token):
    _write("DELETE FROM sessions WHERE token = ?", token)


def elo_of(username, game="caro"):
    if game not in ELO_GAMES:
        return START_ELO
    with closing(_db()) as db:
        row = db.execute(
            "SELECT r.elo FROM elo_ratings r JOIN users u ON u.id = r.user_id "
            "WHERE u.username = ? AND r.game = ?",
            (username, game),
        ).fetchone()
    return row["elo"] if row else START_ELO


def record_game(name_a, name_b, score_a, game="caro"):
    """Cập nhật elo và số ván của đúng trò sau một ván; score_a: 1 a thắng, 0 a thua, 0.5 hòa."""
    if game not in ELO_GAMES:
        return None
    with closing(_db()) as db, db:
        users = {
            row["username"]: row["id"]
            for row in db.execute(
                "SELECT id, username FROM users WHERE username IN (?, ?)", (name_a, name_b)
            )
        }
        if len(users) < 2:
            return None  # một bên đã bị xóa tài khoản: không tính
        id_a, id_b = users[name_a], users[name_b]
        ratings = {
            row["user_id"]: row["elo"]
            for row in db.execute(
                "SELECT user_id, elo FROM elo_ratings WHERE game = ? AND user_id IN (?, ?)",
                (game, id_a, id_b),
            )
        }
        a, b = ratings.get(id_a, START_ELO), ratings.get(id_b, START_ELO)
        delta = round(ELO_K * (score_a - 1 / (1 + 10 ** ((b - a) / 400))))
        new_a, new_b = a + delta, b - delta
        for uid, new_elo in ((id_a, new_a), (id_b, new_b)):
            db.execute(
                """
                INSERT INTO elo_ratings (user_id, game, elo, games) VALUES (?, ?, ?, 1)
                ON CONFLICT(user_id, game) DO UPDATE SET elo = excluded.elo, games = games + 1
                """,
                (uid, game, new_elo),
            )
    return new_a, new_b, delta


def record_ranked_game(ranked_names, game):
    """Cập nhật elo cho ván N người (N >= 2) theo thứ hạng: mỗi cặp tính như một ván với K = 32/(N-1)."""
    if game not in ELO_GAMES or len(ranked_names) < 2:
        return None
    n = len(ranked_names)
    with closing(_db()) as db, db:
        placeholders = ",".join("?" for _ in ranked_names)
        users = {
            row["username"]: row["id"]
            for row in db.execute(
                f"SELECT id, username FROM users WHERE username IN ({placeholders})",
                tuple(ranked_names),
            )
        }
        if len(users) < n:
            return None
        ids = [users[name] for name in ranked_names]
        id_placeholders = ",".join("?" for _ in ids)
        ratings = {
            row["user_id"]: row["elo"]
            for row in db.execute(
                f"SELECT user_id, elo FROM elo_ratings WHERE game = ? AND user_id IN ({id_placeholders})",
                (game, *ids),
            )
        }
        elos = [ratings.get(uid, START_ELO) for uid in ids]
        k = ELO_K / (n - 1)
        raw_deltas = [0.0] * n
        for i in range(n):
            for j in range(i + 1, n):
                exp_i = 1.0 / (1.0 + 10.0 ** ((elos[j] - elos[i]) / 400.0))
                d = k * (1.0 - exp_i)
                raw_deltas[i] += d
                raw_deltas[j] -= d
        result = {}
        for idx, name in enumerate(ranked_names):
            delta = round(raw_deltas[idx])
            new_elo = elos[idx] + delta
            db.execute(
                """
                INSERT INTO elo_ratings (user_id, game, elo, games) VALUES (?, ?, ?, 1)
                ON CONFLICT(user_id, game) DO UPDATE SET elo = excluded.elo, games = games + 1
                """,
                (ids[idx], game, new_elo),
            )
            result[name] = (new_elo, delta)
    return result


def elo_leaderboard(user_id, game="caro", limit=50):
    """Bảng xếp hạng Elo các tài khoản đã duyệt của một trò (chỉ tính người có dòng elo_ratings)."""
    if game not in ELO_GAMES:
        raise ValueError("Trò chơi không hợp lệ.")
    with closing(_db()) as db:
        top_rows = db.execute(
            """
            WITH RankedUsers AS (
                SELECT
                    u.id,
                    u.username,
                    r.elo,
                    ROW_NUMBER() OVER (ORDER BY r.elo DESC, u.username COLLATE NOCASE ASC) AS rank
                FROM elo_ratings r
                JOIN users u ON u.id = r.user_id
                WHERE u.approved = 1 AND r.game = ?
            )
            SELECT rank, username, elo
            FROM RankedUsers
            ORDER BY rank ASC
            LIMIT ?
            """,
            (game, int(limit)),
        ).fetchall()

        me_row = db.execute(
            """
            WITH RankedUsers AS (
                SELECT
                    u.id,
                    r.elo,
                    ROW_NUMBER() OVER (ORDER BY r.elo DESC, u.username COLLATE NOCASE ASC) AS rank
                FROM elo_ratings r
                JOIN users u ON u.id = r.user_id
                WHERE u.approved = 1 AND r.game = ?
            )
            SELECT rank, elo
            FROM RankedUsers
            WHERE id = ?
            """,
            (game, user_id),
        ).fetchone()

    elo_list = [
        {"rank": row["rank"], "username": row["username"], "elo": row["elo"]}
        for row in top_rows
    ]
    me = {"rank": me_row["rank"], "elo": me_row["elo"]} if me_row else None
    return {"elo": elo_list, "me": me}


# ---------- điểm trò chơi một người (solo) ----------
def record_solo(game, user_id, level, ms):
    now = time.time()
    with closing(_db()) as db, db:
        db.execute(
            "INSERT INTO solo_scores (user_id, game, level, ms, finished) VALUES (?, ?, ?, ?, ?)",
            (user_id, str(game), str(level), int(ms), now),
        )


def solo_leaderboard(game, level, limit=20):
    """Thời gian tốt nhất của mỗi người chơi, sắp xếp tăng dần theo mili-giây."""
    with closing(_db()) as db:
        rows = db.execute(
            """
            WITH BestPerUser AS (
                SELECT
                    s.user_id,
                    u.username,
                    s.ms,
                    s.finished,
                    ROW_NUMBER() OVER (
                        PARTITION BY s.user_id
                        ORDER BY s.ms ASC, s.finished ASC
                    ) AS rn
                FROM solo_scores s
                JOIN users u ON u.id = s.user_id
                WHERE s.game = ? AND s.level = ?
            )
            SELECT username, ms, finished
            FROM BestPerUser
            WHERE rn = 1
            ORDER BY ms ASC, finished ASC
            LIMIT ?
            """,
            (str(game), str(level), int(limit)),
        ).fetchall()
    return [
        {
            "rank": idx,
            "username": row["username"],
            "ms": row["ms"],
            "finished": row["finished"],
        }
        for idx, row in enumerate(rows, start=1)
    ]


def solo_best(game, user_id, level):
    """Trả thời gian tốt nhất và thứ hạng tổng thể của người dùng tại cấp độ này, hoặc None."""
    with closing(_db()) as db:
        row = db.execute(
            """
            WITH BestPerUser AS (
                SELECT
                    s.user_id,
                    s.ms,
                    s.finished,
                    ROW_NUMBER() OVER (
                        PARTITION BY s.user_id
                        ORDER BY s.ms ASC, s.finished ASC
                    ) AS rn
                FROM solo_scores s
                WHERE s.game = ? AND s.level = ?
            ),
            RankedUsers AS (
                SELECT
                    user_id,
                    ms,
                    ROW_NUMBER() OVER (
                        ORDER BY ms ASC, finished ASC
                    ) AS rank
                FROM BestPerUser
                WHERE rn = 1
            )
            SELECT ms, rank
            FROM RankedUsers
            WHERE user_id = ?
            """,
            (str(game), str(level), user_id),
        ).fetchone()
    if row is None:
        return None
    return {"ms": row["ms"], "rank": row["rank"]}


# ---------- quản trị (chỉ gọi sau khi đã kiểm tra quyền admin) ----------
def list_users():
    with closing(_db()) as db:
        rows = db.execute("SELECT * FROM users ORDER BY approved, created").fetchall()
        by_user = {}
        for r in db.execute("SELECT user_id, game, elo FROM elo_ratings"):
            if r["game"] in ELO_GAMES:
                by_user.setdefault(r["user_id"], {g: START_ELO for g in ELO_GAMES})[r["game"]] = r["elo"]
    return [
        {
            **_public(row, by_user.get(row["id"])),
            "approved": bool(row["approved"]),
            "created": row["created"],
        }
        for row in rows
    ]


def approve(user_id):
    if not _write("UPDATE users SET approved = 1 WHERE id = ?", user_id):
        raise AuthError("Không tìm thấy tài khoản.")


def reject(user_id):
    """Từ chối = xóa đăng ký đang chờ; không xóa tài khoản đã duyệt."""
    if not _write("DELETE FROM users WHERE id = ? AND approved = 0", user_id):
        raise AuthError("Chỉ từ chối được tài khoản đang chờ duyệt.")


def delete_user(user_id):
    _write("DELETE FROM sessions WHERE user_id = ?", user_id)  # SQLite không tự xóa theo khóa ngoại
    _write("DELETE FROM solo_scores WHERE user_id = ?", user_id)
    _write("DELETE FROM elo_ratings WHERE user_id = ?", user_id)
    if not _write("DELETE FROM users WHERE id = ?", user_id):
        raise AuthError("Không tìm thấy tài khoản.")


def reset_elo(user_id):
    with closing(_db()) as db, db:
        if not db.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
            raise AuthError("Không tìm thấy tài khoản.")
        db.execute("DELETE FROM elo_ratings WHERE user_id = ?", (user_id,))
        db.execute("UPDATE users SET elo = ? WHERE id = ?", (START_ELO, user_id))


def make_admin(user_id):
    if not _write("UPDATE users SET is_admin = 1 WHERE id = ? AND approved = 1", user_id):
        raise AuthError("Chỉ nâng cấp được tài khoản đã duyệt.")


def reset_password(user_id):
    """Đặt mật khẩu ngẫu nhiên, đăng xuất mọi phiên cũ; trả mật khẩu mới cho admin."""
    password = secrets.token_urlsafe(8)
    if not _write("UPDATE users SET password = ? WHERE id = ?", _hash(password), user_id):
        raise AuthError("Không tìm thấy tài khoản.")
    _write("DELETE FROM sessions WHERE user_id = ?", user_id)
    return password
