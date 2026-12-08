"""Máy chủ trò chơi qua mạng LAN: FastAPI + WebSocket, phục vụ luôn giao diện Vue.

Phải đăng nhập (cookie "session", xem /api/login) mới dùng được /ws và /api/rooms.
Ghế trong phòng gắn với tài khoản, nên tải lại trang hay đổi máy vẫn về đúng ghế.

Giao thức WebSocket (/ws), mọi tin nhắn là JSON có trường "type":
  client -> server
    create      {game: "caro"|"go"|"xiangqi"|"battleship", mode: "pvp"|"bot", rows, cols, strict, level, side, size, komi}
    join        {room}
    move        {r, c}                    caro / cờ vây
    move_piece  {fr, fc, tr, tc}          cờ tướng
    place_ships {ships | random: true}    hải chiến
    fire        {r, c}                    hải chiến
    pass        {}                        cờ vây
    roll        {}                        cờ cá ngựa: đổ xúc xắc
    move_horse  {horse: 0..3, jump?: bool} cờ cá ngựa: chọn ngựa đi (jump: đổ 1 nhảy tới cửa chuồng gần nhất)
    undo        {}                        đấu người: thành yêu cầu, chờ đối thủ đồng ý
    restart     {}                        đấu người, ván đang dở: người bấm bị tính thua
    ready       {}                        đấu người: bật/tắt sẵn sàng; cả hai sẵn sàng thì ván bắt đầu
    respond     {accept: bool}            đối thủ trả lời yêu cầu đi lại (room.request)
    chat        {channel, text}           gửi tin nhắn chat ("lobby" | "room", tối đa 300 ký tự)
    challenge   {to, game, turnSeconds}   thách đấu người đang online (hết hạn sau 30 giây)
    challenge_reply  {id, accept: bool}   người được thách nhận / từ chối; nhận thì cả hai vào phòng đấu người mới
    challenge_cancel {id}                 người thách hủy lời thách
  Ván đấu người kết thúc (thắng, hòa, hết giờ, rời phòng, bỏ ván) thì tính elo (Hub.rate).
    leave       {}
  server -> client
    joined      {room, side}              side = null: người xem
    state       {room: <Room.snapshot>}
    chat        {channel, room?, message} tin nhắn chat mới ({id, name, text, at, admin})
    chat_history {channel, room?, messages} lịch sử chat khi kết nối (lobby) hoặc vào phòng (room)
    online      {users: [{name, status, room, game}]}  status: playing | waiting | bot | watching | idle
    challenge   {id, from, to, game, turnSeconds, expiresIn}   lời thách gửi tới mình
    challenge_sent   {id, from, to, game, turnSeconds, expiresIn}  lời thách mình đã gửi
    challenge_closed {id, ..., reason}    accepted | declined | expired | cancelled | offline
    error       {message}
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from caro_game import EMPTY, LEVELS, O, X
from go_game import GO_LEVELS, GO_SIZES
from minesweeper_game import MINES_LEVELS
from sudoku_game import SUDOKU_LEVELS, SudokuGame, generate as generate_sudoku
from xiangqi_game import XIANGQI_LEVELS
from battleship_game import BATTLESHIP_LEVELS
from cangua_game import CANGUA_LEVELS

from . import auth, mines, sudoku
from .challenge import STATUS_ORDER, TTL as CHALLENGE_TTL, ChallengeStore, status_in
from .chat import ChatStore
from .game import MAX_SIZE, MIN_SIZE, GameError, Room, new_code
from .games import GAMES

log = logging.getLogger("caro.server")

DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
EMPTY_ROOM_TTL = 600  # giây: phòng không còn ai kết nối sẽ bị xóa


class Client:
    _seq = 0

    def __init__(self, ws, username, is_admin=False):
        self.ws = ws
        self.room: Room | None = None
        self.token = username  # khóa ghế trong phòng
        self.is_admin = is_admin
        Client._seq += 1
        self.seq = Client._seq  # kết nối mới hơn có số lớn hơn (nhận thách: đưa tab mới nhất vào phòng)


class Hub:
    def __init__(self):
        self.rooms: dict[str, Room] = {}
        self.clients: dict[str, set[Client]] = {}
        self.all_clients: set[Client] = set()
        self.bots: dict[str, Any] = {}
        self.chat = ChatStore()
        self.challenges = ChallengeStore()
        self._presence_timer = None
        self._presence_loop = None
        self._last_presence = None

    # ---------- người đang online ----------
    def online_users(self):
        """Mỗi tài khoản một dòng (nhiều tab tính một), trạng thái bận nhất trong các tab."""
        users = {}
        for c in self.all_clients:
            status = status_in(c.room, c.token)
            cur = users.get(c.token)
            if cur is None or STATUS_ORDER.index(status) < STATUS_ORDER.index(cur["status"]):
                users[c.token] = {"name": c.token, "status": status,
                                  "room": c.room.code if c.room else None,
                                  "game": getattr(c.room, "game_type", None) if c.room else None}
        return sorted(users.values(), key=lambda u: u["name"].lower())

    def statuses(self):
        return {u["name"]: u["status"] for u in self.online_users()}

    def presence_changed(self):
        """Gom thay đổi: gửi danh sách online tối đa 0,5 giây một lần và chỉ khi thật sự khác."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return  # gọi ngoài event loop (test dựng phòng trực tiếp): bỏ qua
        # Hẹn giờ đặt trên một loop đã đóng (mỗi TestClient một loop) sẽ không bao giờ chạy: đặt lại.
        if self._presence_timer is not None and self._presence_loop is loop:
            return
        self._presence_loop = loop
        self._presence_timer = loop.call_later(0.5, self._send_presence)

    def _send_presence(self):
        self._presence_timer = None
        users = self.online_users()
        if users == self._last_presence:
            return
        self._last_presence = users
        payload = {"type": "online", "users": users}
        for c in list(self.all_clients):
            asyncio.create_task(send(c.ws, payload))

    def clients_of(self, name):
        return [c for c in self.all_clients if c.token == name]

    def tell(self, names, payload):
        for name in names:
            for c in self.clients_of(name):
                asyncio.create_task(send(c.ws, payload))

    def close_challenge(self, cid, reason):
        ch = self.challenges.pending.pop(cid, None)
        if ch is None:
            return None
        if ch["timer"] is not None:
            ch["timer"].cancel()
        self.tell({ch["from"], ch["to"]}, {"type": "challenge_closed", **ChallengeStore.public(ch), "reason": reason})
        return ch

    def user_offline(self, name):
        """Tài khoản không còn tab nào: hủy các lời thách của họ hoặc gửi tới họ."""
        if self.clients_of(name):
            return
        for cid, ch in list(self.challenges.pending.items()):
            if name in (ch["from"], ch["to"]):
                self.close_challenge(cid, "offline")

    # ---------- phòng ----------
    def create(self, client, msg):
        loop = asyncio.get_running_loop()
        code = new_code(self.rooms)
        game_type = msg.get("game", "caro")
        spec = GAMES.get(game_type, GAMES["caro"])
        room = spec.make_room(code, msg)
        self.rooms[code] = room
        self.clients[code] = set()
        if room.mode == "bot" and spec.make_bot:
            self.bots[code] = spec.make_bot(room, loop, lambda: self.publish(code))
        return self.join(client, room, prefer=msg.get("side", spec.default_side))

    def join(self, client, room, prefer=None):
        self.leave(client)
        side = room.take_seat(client.token, client.token, prefer)
        client.room = room
        self.clients[room.code].add(client)
        if side is not None:
            room.seats[side].online += 1
            room.seats[side].elo = auth.elo_of(client.token, getattr(room, "game_type", "caro"))
        room.empty_since = None
        return side

    def leave(self, client, give_up=False):
        """give_up: người chơi bấm "Rời phòng" (nhả ghế); False: chỉ mất kết nối (giữ ghế)."""
        room = client.room
        if room is None:
            return
        self.clients.get(room.code, set()).discard(client)
        side = room.side_of(client.token)
        if side is not None:
            room.seats[side].online -= 1
            if give_up and room.mode == "pvp":
                keep_seat = getattr(room, "keep_seat_on_forfeit", False) and room.started and room.winner == 0
                room.forfeit(side, "rời phòng")  # tính elo trước khi nhả ghế
                self.rate(room)
                if not keep_seat:
                    # Phòng thành "đang chờ": ai cũng vào được, kể cả người vừa rời.
                    room.seats[side], room.request = None, None
                    room.seat_freed(side)
        if not self.clients.get(room.code):
            room.empty_since = time.monotonic()
        client.room = None
        self.publish(room.code)

    def remove(self, code):
        self.rooms.pop(code, None)
        self.clients.pop(code, None)
        self.chat.drop_room(code)
        bot = self.bots.pop(code, None)
        if bot is not None:
            bot.close()

    def check_clocks(self):
        now = time.monotonic()
        for room in list(self.rooms.values()):
            if room.turn_deadline is not None and now >= room.turn_deadline:
                room.timeout()
                self.changed(room)
            check = getattr(room, "check_disconnects", None)
            if check is not None and check(now):
                self.changed(room)  # changed() tính elo nếu ván vừa kết thúc

    def cleanup(self):
        now = time.monotonic()
        for code, room in list(self.rooms.items()):
            if room.empty_since is not None and now - room.empty_since > EMPTY_ROOM_TTL:
                self.remove(code)

    # ---------- gửi trạng thái ----------
    def publish(self, code):
        """Gửi trạng thái mới cho mọi người trong phòng (gọi từ event loop)."""
        room = self.rooms.get(code)
        if room is None:
            return
        bot = self.bots.get(code)
        thinking = bot.thinking if bot else False
        room.sync_clock()
        for client in list(self.clients.get(code, ())):
            payload = {"type": "state", "room": room.snapshot(client.token, thinking)}
            asyncio.create_task(send(client.ws, payload))
        room.notice = ""
        self.presence_changed()  # vào/rời phòng, ván bắt đầu/kết thúc làm đổi trạng thái online

    def rate(self, room):
        """Ván đấu người vừa kết thúc (thắng, thua, hòa, xin thua): tính elo đúng một lần."""
        if room.mode != "pvp" or room.winner == EMPTY or room.rated:
            return
        room.rated = True
        if hasattr(room, "ranked_tokens"):
            tokens = room.ranked_tokens()
            if len(tokens) < 2:
                return
            result = auth.record_ranked_game(tokens, getattr(room, "game_type", "caro"))
            if result:
                for seat in room.seats.values():
                    if seat is not None and seat.token in result:
                        seat.elo, seat.elo_delta = result[seat.token]
            return
        x, o = room.seats[X], room.seats[O]
        if x is None or o is None:
            return
        score = 0.5 if room.winner == -1 else float(room.winner == X)
        result = auth.record_game(x.token, o.token, score, getattr(room, "game_type", "caro"))
        if result:
            x.elo, o.elo, x.elo_delta = result
            o.elo_delta = -x.elo_delta

    def changed(self, room, *, reset_bot=False):
        self.rate(room)
        bot = self.bots.get(room.code)
        if bot is not None:
            if reset_bot:
                bot.reset()
            else:
                bot.sync()
        self.publish(room.code)

    def room_list(self):
        """Mọi phòng còn người kết nối: đang chờ, đang chơi, hoặc đấu máy."""
        result = []
        for room in self.rooms.values():
            if not self.clients.get(room.code):
                continue  # phòng trống, sắp bị xóa
            status = "bot" if room.mode == "bot" else "waiting" if room.waiting else "playing"
            result.append({"code": room.code, "game": getattr(room, "game_type", "caro"),
                           "status": status, "rows": room.rows,
                           "cols": room.cols, "strict": getattr(room, "strict", False),
                           "moves": len(room.history),
                           "turnSeconds": room.turn_seconds,
                           "maxPlayers": len(getattr(room, "active_colors", (1, 2))),
                           "players": [s.name for s in room.seats.values() if s is not None],
                           "viewers": len(self.clients[room.code])})
        # Phòng đang chờ lên đầu để vào nhanh.
        result.sort(key=lambda r: (r["status"] != "waiting", r["code"]))
        return result


async def send(ws, payload):
    try:
        await ws.send_json(payload)
    except Exception:
        pass  # kết nối đã đóng; vòng nhận tin sẽ dọn dẹp


def lan_addresses():
    """Địa chỉ IPv4 trong mạng LAN; card mạng chính (có route ra ngoài) đứng đầu."""
    primary = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))  # UDP connect: không gửi gói tin nào
            primary = probe.getsockname()[0]
    except OSError:
        pass
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    # Card ảo (WSL, Hyper-V, Docker) thường ở 172.16-31.x; xếp sau 192.168.x và 10.x.
    rank = lambda ip: (ip != primary, not ip.startswith(("192.168.", "10.")), ip)
    return sorted((ip for ip in found | {primary} if ip and not ip.startswith("127.")),
                  key=rank)


hub = Hub()


@asynccontextmanager
async def lifespan(_app):
    auth.load_env()
    auth.init()

    async def cleanup_loop():
        while True:
            await asyncio.sleep(60)
            hub.cleanup()
            mines.cleanup_games()
            sudoku.cleanup_games()

    async def clock_loop():
        while True:
            await asyncio.sleep(0.5)
            hub.check_clocks()
    tasks = [asyncio.create_task(cleanup_loop()), asyncio.create_task(clock_loop())]
    yield
    for task in tasks:
        task.cancel()
    for code in list(hub.rooms):
        hub.remove(code)


app = FastAPI(title="Trò chơi mạng LAN", lifespan=lifespan)
COOKIE = "session"


class Credentials(BaseModel):
    username: str
    password: str


def current_user(request: Request):
    user = auth.user_for(request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "Bạn cần đăng nhập.")
    return user


def start_session(response, token, user):
    response.set_cookie(COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, samesite="lax")
    return user


@app.post("/api/register")
def register(body: Credentials):
    try:
        auth.register(body.username, body.password)
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"pending": True}


@app.post("/api/login")
def login(body: Credentials, response: Response):
    try:
        return start_session(response, *auth.login(body.username, body.password))
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.logout(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE)
    return {}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return user


class PasswordChange(BaseModel):
    current: str
    new: str


@app.post("/api/password")
def change_password(body: PasswordChange, request: Request, user=Depends(current_user)):
    try:
        auth.change_password(user["id"], body.current, body.new, request.cookies.get(COOKIE))
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {}


def current_admin(user=Depends(current_user)):
    if not user["isAdmin"]:
        raise HTTPException(403, "Chỉ admin mới dùng được chức năng này.")
    return user


@app.get("/api/admin/users", dependencies=[Depends(current_admin)])
def admin_users():
    return auth.list_users()


ADMIN_ACTIONS = {"approve": auth.approve, "reject": auth.reject, "make-admin": auth.make_admin,
                 "reset-password": auth.reset_password, "delete": auth.delete_user,
                 "reset-elo": auth.reset_elo}


class NewUser(BaseModel):
    username: str
    password: str | None = None  # trống: máy chủ sinh ngẫu nhiên
    admin: bool = False


@app.post("/api/admin/users")
def admin_create_user(body: NewUser, admin=Depends(current_admin)):
    try:
        password = auth.create_user(body.username, body.password, body.admin)
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"username": body.username.strip(), "password": password}


@app.post("/api/admin/users/{user_id}/{action}")
def admin_action(user_id: int, action: str, admin=Depends(current_admin)):
    if action not in ADMIN_ACTIONS:
        raise HTTPException(404, "Không có chức năng này.")
    if action == "delete" and user_id == admin["id"]:
        raise HTTPException(400, "Không thể tự xóa tài khoản của chính mình.")
    try:
        password = ADMIN_ACTIONS[action](user_id)
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"password": password} if password else {}


@app.get("/api/info", dependencies=[Depends(current_user)])
def info():
    return {
        "lan": lan_addresses(),
        "levels": [{"id": i, "name": name, "seconds": seconds}
                   for i, (name, seconds, _depth, _limit) in enumerate(LEVELS)],
        "goLevels": [{"id": i, "name": name, "seconds": seconds}
                     for i, (name, seconds) in enumerate(GO_LEVELS)],
        "xiangqiLevels": [{"id": i, "name": name, "seconds": seconds}
                          for i, (name, seconds) in enumerate(XIANGQI_LEVELS)],
        "battleshipLevels": [{"id": i, "name": name, "seconds": seconds}
                             for i, (name, seconds) in enumerate(BATTLESHIP_LEVELS)],
        "canguaLevels": [{"id": i, "name": name, "seconds": seconds}
                         for i, (name, seconds) in enumerate(CANGUA_LEVELS)],
        "goSizes": list(GO_SIZES),
        "minesLevels": [{"id": k, "name": name, "rows": r, "cols": c, "mines": m}
                        for k, (name, r, c, m) in MINES_LEVELS.items()],
        "sudokuLevels": [{"id": k, "name": name, "clues": clues}
                         for k, (name, clues) in SUDOKU_LEVELS.items()],
        "minSize": MIN_SIZE,
        "maxSize": MAX_SIZE,
    }


def _extract_mines_coords(body: object) -> tuple[int, int]:
    if not isinstance(body, dict):
        raise HTTPException(400, "Dữ liệu gửi lên phải là đối tượng JSON.")
    if "r" not in body or "c" not in body:
        raise HTTPException(400, "Thiếu tọa độ ô (r, c).")
    r, c = body["r"], body["c"]
    if type(r) is not int or type(c) is not int:
        raise HTTPException(400, "Tọa độ r và c phải là số nguyên.")
    return r, c


@app.post("/api/mines/new")
async def mines_new(request: Request, user=Depends(current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Dữ liệu không đúng định dạng JSON.")
    if not isinstance(body, dict) or "level" not in body:
        raise HTTPException(400, "Thiếu cấp độ chơi.")
    level = body["level"]
    if not isinstance(level, str) or level not in MINES_LEVELS:  # list/dict không băm được
        raise HTTPException(400, "Cấp độ không hợp lệ.")
    active = mines.new_game(user["id"], level)
    return active.snapshot()


@app.post("/api/mines/reveal")
async def mines_reveal(request: Request, user=Depends(current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Dữ liệu không đúng định dạng JSON.")
    r, c = _extract_mines_coords(body)
    active = mines.get_game(user["id"])
    if active is None:
        raise HTTPException(400, "Chưa tạo ván chơi.")
    try:
        active.on_reveal(r, c)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return active.snapshot()


@app.post("/api/mines/flag")
async def mines_flag(request: Request, user=Depends(current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Dữ liệu không đúng định dạng JSON.")
    r, c = _extract_mines_coords(body)
    active = mines.get_game(user["id"])
    if active is None:
        raise HTTPException(400, "Chưa tạo ván chơi.")
    try:
        active.on_flag(r, c)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return active.snapshot()


@app.get("/api/mines/state")
def mines_state(user=Depends(current_user)):
    active = mines.get_game(user["id"])
    return active.snapshot() if active else None


@app.get("/api/mines/leaderboard")
def mines_leaderboard_route(level: str = "easy", user=Depends(current_user)):
    if level not in MINES_LEVELS:
        raise HTTPException(400, "Cấp độ không hợp lệ.")
    top = auth.solo_leaderboard("minesweeper", level, limit=20)
    me = auth.solo_best("minesweeper", user["id"], level)
    return {"top": top, "me": me}


def _extract_sudoku_cell(body: object) -> tuple[int, int, int]:
    if not isinstance(body, dict):
        raise HTTPException(400, "Dữ liệu gửi lên phải là đối tượng JSON.")
    if "r" not in body or "c" not in body or "v" not in body:
        raise HTTPException(400, "Thiếu thông tin ô (r, c, v).")
    r, c, v = body["r"], body["c"], body["v"]
    if type(r) is not int or type(c) is not int or type(v) is not int:
        raise HTTPException(400, "Tọa độ r, c và giá trị v phải là số nguyên.")
    return r, c, v


@app.post("/api/sudoku/new")
async def sudoku_new(request: Request, user=Depends(current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Dữ liệu không đúng định dạng JSON.")
    if not isinstance(body, dict) or "level" not in body:
        raise HTTPException(400, "Thiếu cấp độ chơi.")
    level = body["level"]
    if not isinstance(level, str) or level not in SUDOKU_LEVELS:
        raise HTTPException(400, "Cấp độ không hợp lệ.")
    puzzle, solution = await asyncio.to_thread(generate_sudoku, level)
    active = sudoku.new_game(user["id"], level, game=SudokuGame(puzzle, solution))
    return active.snapshot()


@app.post("/api/sudoku/set")
async def sudoku_set(request: Request, user=Depends(current_user)):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Dữ liệu không đúng định dạng JSON.")
    r, c, v = _extract_sudoku_cell(body)
    active = sudoku.get_game(user["id"])
    if active is None:
        raise HTTPException(400, "Chưa tạo ván chơi.")
    try:
        active.on_set(r, c, v)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return active.snapshot()


@app.post("/api/sudoku/hint")
async def sudoku_hint(user=Depends(current_user)):  # async: sửa ván cùng luồng với /set, không ghi điểm 2 lần
    active = sudoku.get_game(user["id"])
    if active is None:
        raise HTTPException(400, "Chưa tạo ván chơi.")
    try:
        active.on_hint()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return active.snapshot()


@app.get("/api/sudoku/state")
def sudoku_state(user=Depends(current_user)):
    active = sudoku.get_game(user["id"])
    return active.snapshot() if active else None


@app.get("/api/sudoku/leaderboard")
def sudoku_leaderboard_route(level: str = "easy", user=Depends(current_user)):
    if not isinstance(level, str) or level not in SUDOKU_LEVELS:
        raise HTTPException(400, "Cấp độ không hợp lệ.")
    top = auth.solo_leaderboard("sudoku", level, limit=20)
    me = auth.solo_best("sudoku", user["id"], level)
    return {"top": top, "me": me}


@app.get("/api/leaderboard")
def general_leaderboard(game: str = "caro", user=Depends(current_user)):
    if not isinstance(game, str) or game not in auth.ELO_GAMES:
        raise HTTPException(400, "Trò chơi không hợp lệ.")
    return auth.elo_leaderboard(user["id"], game=game, limit=50)


@app.get("/api/rooms", dependencies=[Depends(current_user)])
def rooms():
    return hub.room_list()


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    await ws.accept()
    user = await asyncio.to_thread(auth.user_for, ws.cookies.get(COOKIE))
    if user is None:
        await ws.close(code=4401, reason="Bạn cần đăng nhập.")
        return
    client = Client(ws, user["username"], bool(user.get("isAdmin")))
    hub.all_clients.add(client)
    await send(ws, {"type": "chat_history", "channel": "lobby", "messages": hub.chat.history("lobby")})
    await send(ws, {"type": "online", "users": hub.online_users()})
    for ch in hub.challenges.pending.values():  # tab mới mở vẫn thấy lời thách đang chờ
        if ch["to"] == client.token:
            await send(ws, {"type": "challenge", **ChallengeStore.public(ch)})
        elif ch["from"] == client.token:
            await send(ws, {"type": "challenge_sent", **ChallengeStore.public(ch)})
    hub.presence_changed()
    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict):
                continue
            try:
                await handle(client, msg)
            except GameError as exc:
                await send(ws, {"type": "error", "message": str(exc)})
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("Lỗi kết nối WebSocket")
    finally:
        hub.all_clients.discard(client)
        hub.leave(client)
        hub.user_offline(client.token)
        hub.presence_changed()


async def handle_challenge(client, kind, msg):
    store = hub.challenges
    if kind == "challenge":
        ch = store.create(client.token, msg, hub.statuses())
        loop = asyncio.get_running_loop()
        ch["timer"] = loop.call_later(CHALLENGE_TTL, hub.close_challenge, ch["id"], "expired")
        hub.tell([ch["to"]], {"type": "challenge", **ChallengeStore.public(ch)})
        hub.tell([ch["from"]], {"type": "challenge_sent", **ChallengeStore.public(ch)})
        return
    cid = msg.get("id")
    ch = store.pending.get(cid) if isinstance(cid, str) else None
    if kind == "challenge_cancel":
        if ch is None or ch["from"] != client.token:
            raise GameError("Lời thách đấu không còn hiệu lực.")
        hub.close_challenge(cid, "cancelled")
        return
    # challenge_reply
    if ch is None or ch["to"] != client.token:
        raise GameError("Lời thách đấu không còn hiệu lực.")
    if msg.get("accept") is not True:
        hub.close_challenge(cid, "declined")
        return
    sender = max(hub.clients_of(ch["from"]), key=lambda c: c.seq, default=None)
    if sender is None:
        hub.close_challenge(cid, "offline")
        raise GameError(f"{ch['from']} đã thoát, không vào ván được.")
    statuses = hub.statuses()
    for name in (ch["from"], ch["to"]):
        if statuses.get(name) == "playing":
            hub.close_challenge(cid, "cancelled")
            raise GameError(f"{name} đang trong một ván đấu khác.")
    hub.close_challenge(cid, "accepted")
    # Người thách tạo phòng (ngồi bên đi trước), người nhận vào bên còn lại.
    side_a = hub.create(sender, {"game": ch["game"], "mode": "pvp", "turnSeconds": ch["turnSeconds"]})
    room = sender.room
    side_b = hub.join(client, room)
    await joined(sender, side_a)
    await joined(client, side_b)
    hub.changed(room)


async def handle_chat(client, msg):
    channel = msg.get("channel")
    room_code = client.room.code if client.room else None
    entry = hub.chat.add_message(channel, room_code, client.token, client.is_admin, msg.get("text"))
    if channel == "lobby":
        payload = {"type": "chat", "channel": "lobby", "message": entry}
        targets = list(hub.all_clients)
    else:
        payload = {"type": "chat", "channel": "room", "room": room_code, "message": entry}
        targets = list(hub.clients.get(room_code, ()))
    for target in targets:
        asyncio.create_task(send(target.ws, payload))


async def handle(client, msg):
    kind = msg.get("type")
    if kind == "create":
        side = hub.create(client, msg)
        await joined(client, side)
        hub.changed(client.room)
        return
    if kind == "join":
        room = hub.rooms.get(str(msg.get("room", "")).strip().upper())
        if room is None:
            raise GameError("Không tìm thấy phòng. Kiểm tra lại mã phòng.")
        side = hub.join(client, room)
        await joined(client, side)
        hub.changed(room)
        return
    if kind == "leave":
        hub.leave(client, give_up=True)
        return
    if kind == "chat":
        await handle_chat(client, msg)
        return
    if kind in ("challenge", "challenge_reply", "challenge_cancel"):
        await handle_challenge(client, kind, msg)
        return
    room = client.room
    if room is None:
        raise GameError("Bạn chưa vào phòng nào.")
    side = room.side_of(client.token)
    if kind in ("move", "move_piece", "place_ships", "fire", "pass", "roll", "move_horse"):
        actions = getattr(room, "actions", {})
        handler = actions.get(kind)
        if handler is not None:
            handler(room, side, msg)
            hub.changed(room)
        else:
            if kind == "move":
                err = getattr(room, "move_error", None)
                if err:
                    raise GameError(err)
            elif kind == "move_piece":
                raise GameError("Phòng này không phải cờ tướng.")
            elif kind in ("place_ships", "fire"):
                raise GameError("Phòng này không phải hải chiến.")
            elif kind in ("roll", "move_horse"):
                raise GameError("Phòng này không phải cờ cá ngựa.")
            elif kind == "pass":
                raise GameError("Trò chơi này không có tính năng bỏ lượt.")
            raise GameError("Lệnh không hợp lệ.")
    elif kind == "undo":
        room.undo(side)
        hub.changed(room, reset_bot=True)
    elif kind == "restart":
        room.forfeit(side, "bỏ ván giữa chừng")  # đấu người, ván dở: thua trước, rồi mới ván mới
        hub.rate(room)
        room.restart(side)
        hub.changed(room, reset_bot=True)
    elif kind == "ready":
        room.toggle_ready(side)
        hub.changed(room)
    elif kind == "respond":
        room.respond(side, msg.get("accept") is True)
        hub.changed(room)
    else:
        raise GameError("Lệnh không hợp lệ.")


async def joined(client, side):
    code = client.room.code
    await send(client.ws, {"type": "joined", "room": code, "side": side})
    await send(client.ws, {
        "type": "chat_history",
        "channel": "room",
        "room": code,
        "messages": hub.chat.history("room", code),
    })


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
else:
    @app.get("/", response_class=HTMLResponse)
    def missing_build():
        return ("<h1>Chưa build giao diện</h1><p>Chạy <code>npm install</code> và "
                "<code>npm run build</code> trong thư mục <code>web</code>, hoặc dùng "
                "<code>npm run dev</code> khi phát triển.</p>")
