// Tài khoản + kết nối WebSocket dùng chung cho cả ứng dụng. Giao thức: xem server/app.py.
import { reactive } from 'vue'
import { GAMES } from './games.js'
import { notifyBrowser, playChallenge, playChat, playResult, playTurn } from './alerts.js'

export const X = 1
export const O = 2
export const sideName = (side) => (side === X ? 'X' : side === O ? 'O' : '')

// Tiền tố 'caro.' trong localStorage (như 'caro.game', 'caro.hub_filter'...) được giữ lại vì lý do tương thích ngược.
function load(key) {
  try { return localStorage.getItem(key) } catch { return null }
}
function save(key, value) {
  try {
    if (value == null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch { /* chế độ ẩn danh: bỏ qua */ }
}

const VALID_DEDICATED_GAMES = ['minesweeper', 'sudoku', 'admin', 'password', 'leaderboard']
function loadSavedGame() {
  const g = load('caro.game')
  return VALID_DEDICATED_GAMES.includes(g) ? g : null
}

export const state = reactive({
  user: null,      // {id, username, isAdmin} sau khi đăng nhập
  checked: false,  // đã hỏi máy chủ xem còn phiên đăng nhập chưa
  game: loadSavedGame(),  // trò chơi đang chọn; null: sảnh chung
  connected: false,
  code: null,   // mã phòng đang ở
  room: null,   // trạng thái phòng do máy chủ gửi
  error: '',
  errorType: 'error',  // 'error' (đỏ) | 'info' (trung tính)
  chat: { lobby: [], room: [], unread: { lobby: 0, room: 0 } },
  online: [],     // [{name, status, room, game}] người đang online
  challenges: [], // lời thách gửi tới mình: {id, from, game, turnSeconds, expiresAt}
  outgoing: [],   // lời thách mình đã gửi, đang chờ trả lời
})

export const chatView = reactive({ open: false, channel: 'lobby' })

// Chế độ gọn: trong phòng chỉ còn bàn cờ + một dòng trạng thái (để thu cửa sổ vào góc màn hình).
// Cửa sổ nhỏ mở bằng ?compact=1 thì bật sẵn và không ghi đè lựa chọn của cửa sổ chính.
const compactFromUrl = new URLSearchParams(location.search).get('compact') === '1'
export const ui = reactive({ compact: compactFromUrl || load('caro.compact') === '1' })
export function setCompact(on) {
  ui.compact = on
  if (!compactFromUrl) save('caro.compact', on ? '1' : null)
}

let ws = null
let retry = 0
let pending = []
let errorTimer = null

export function showError(message) {
  state.error = message
  state.errorType = 'error'
  clearTimeout(errorTimer)
  errorTimer = setTimeout(() => { state.error = '' }, 4000)
}

export function showInfo(message) {
  state.error = message
  state.errorType = 'info'
  clearTimeout(errorTimer)
  errorTimer = setTimeout(() => { state.error = '' }, 4000)
}

const gameName = (id) => GAMES.find((g) => g.id === (id || 'caro'))?.name || 'Trò chơi'

function isMyTurn(r) {
  if (!r || r.winner !== 0 || !r.started || r.you == null) return false
  if (r.game === 'battleship' && r.phase !== 'playing') return false
  return r.current === r.you
}

// ---------- tài khoản ----------
export async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Có lỗi xảy ra.')
  return data
}

export async function checkSession() {
  try { state.user = await api('/api/me') } catch { state.user = null }
  state.checked = true
  if (state.user) connect()
}

export async function login(username, password) {
  state.user = await api('/api/login', { username, password })
  connect()
}

export const changePassword = (current, next) => api('/api/password', { current, new: next })

// Tài khoản mới chờ admin duyệt, chưa đăng nhập được ngay.
export const register = (username, password) => api('/api/register', { username, password })

export async function logout() {
  await api('/api/logout', {}).catch(() => {})
  state.user = state.code = state.room = null
  state.chat.lobby = []
  state.chat.room = []
  state.chat.unread = { lobby: 0, room: 0 }
  state.online = []
  state.challenges = []
  state.outgoing = []
  ws?.close()
}

export function chooseGame(game) {
  state.game = game
  save('caro.game', game)
}

// ---------- WebSocket ----------
function url() {
  return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`
}

function send(msg) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg))
  else pending.push(msg)
}

function setRoomInUrl(code) {
  const next = new URL(location.href)
  if (code) next.searchParams.set('room', code)
  else next.searchParams.delete('room')
  history.replaceState(null, '', next)
}

function handle(msg) {
  if (msg.type === 'joined') {
    if (msg.room !== state.code) {
      // Máy chủ có thể đưa vào phòng mới (vd nhận thách đấu): bỏ trạng thái của phòng cũ.
      state.room = null
      state.chat.room = []
      state.chat.unread.room = 0
    }
    state.code = msg.room
    setRoomInUrl(msg.room)
  } else if (msg.type === 'state') {
    msg.room.receivedAt = Date.now()  // turnLeft tính từ lúc nhận, đồng hồ máy chủ có thể lệch
    if (msg.room.code === state.code) {
      const prev = state.room
      const next = msg.room
      state.room = next
      // Đặt âm thanh + thông báo tại đây (1 kết nối WebSocket chung cho cả cửa sổ chính và PiP) để không kêu trùng.
      if (prev && prev.code === next.code) {
        if (prev.winner === 0 && next.winner !== 0 && next.you != null) {
          const outcome = next.winner === -1 ? 'draw' : next.winner === next.you ? 'win' : 'lose'
          playResult(outcome)
        } else if (isMyTurn(next) && !isMyTurn(prev)) {
          playTurn()
          notifyBrowser(`Tới lượt bạn — ${gameName(next.game)}`)
        }
      }
    }
    const elo = msg.room.players?.[String(msg.room.you)]?.elo  // elo mới sau mỗi ván
    if (elo != null && state.user) {
      const g = msg.room.game || 'caro'
      if (!state.user.elos) state.user.elos = {}
      state.user.elos[g] = elo
      state.user.elo = Math.max(elo, ...Object.values(state.user.elos))
    }
  } else if (msg.type === 'chat_history') {
    if (msg.channel === 'lobby') {
      state.chat.lobby = msg.messages || []
    } else if (msg.channel === 'room' && msg.room === state.code) {
      state.chat.room = msg.messages || []
    }
  } else if (msg.type === 'chat') {
    const fromOther = msg.message?.name && msg.message.name !== state.user?.username
    if (msg.channel === 'lobby') {
      state.chat.lobby.push(msg.message)
      if (state.chat.lobby.length > 100) state.chat.lobby.shift()
      if (!(chatView.open && chatView.channel === 'lobby')) state.chat.unread.lobby++
      if (fromOther && (!chatView.open || document.hidden)) playChat()
    } else if (msg.channel === 'room' && msg.room === state.code) {
      state.chat.room.push(msg.message)
      if (state.chat.room.length > 50) state.chat.room.shift()
      if (!(chatView.open && chatView.channel === 'room')) state.chat.unread.room++
      if (fromOther) {
        playChat()
        const raw = msg.message.text || ''
        const snippet = raw.length > 60 ? `${raw.slice(0, 60)}…` : raw
        notifyBrowser(`${msg.message.name}: ${snippet}`)
      }
    }
  } else if (msg.type === 'online') {
    state.online = msg.users || []
  } else if (msg.type === 'challenge' || msg.type === 'challenge_sent') {
    const list = msg.type === 'challenge' ? state.challenges : state.outgoing
    if (!list.some((c) => c.id === msg.id)) {
      list.push({ ...msg, expiresAt: Date.now() + (msg.expiresIn || 0) * 1000 })
      if (msg.type === 'challenge') {
        playChallenge()
        notifyBrowser(`${msg.from} thách bạn chơi ${gameName(msg.game)}`)
      }
    }
  } else if (msg.type === 'challenge_closed') {
    state.challenges = state.challenges.filter((c) => c.id !== msg.id)
    const mine = state.outgoing.some((c) => c.id === msg.id)
    state.outgoing = state.outgoing.filter((c) => c.id !== msg.id)
    const why = { declined: 'đã từ chối lời thách đấu.', expired: 'không trả lời, lời thách đã hết hạn.',
                  offline: 'đã thoát, lời thách bị hủy.' }[msg.reason]
    if (mine && why) showInfo(`${msg.to} ${why}`)  // tin bình thường, không phải lỗi
  } else if (msg.type === 'error') {
    showError(msg.message)
    // Vào phòng thất bại (mã sai, phòng đã bị xóa): quay lại sảnh.
    if (!state.room) { state.code = null; setRoomInUrl(null) }
  }
}

function connect() {
  if (ws) return
  ws = new WebSocket(url())
  ws.onopen = () => {
    state.connected = true
    retry = 0
    // Mất mạng rồi kết nối lại: vào lại phòng cũ (ghế gắn với tài khoản).
    const queued = pending
    pending = []
    if (state.code && !queued.some((m) => m.type === 'join' || m.type === 'create')) {
      joinRoom(state.code)
    }
    queued.forEach(send)
  }
  ws.onmessage = (event) => handle(JSON.parse(event.data))
  ws.onclose = (event) => {
    state.connected = false
    ws = null
    if (event.code === 4401) state.user = null  // phiên đăng nhập hết hạn
    if (state.user) setTimeout(connect, Math.min(5000, 500 * 2 ** retry++))
  }
}

// ---------- phòng ----------
export function createRoom(options) {
  state.room = null
  state.chat.room = []
  state.chat.unread.room = 0
  send({ type: 'create', ...options })
}

export function joinRoom(code) {
  code = String(code || '').trim().toUpperCase()
  if (!code) return
  if (code !== state.code) {
    state.room = null
    state.chat.room = []
    state.chat.unread.room = 0
  }
  state.code = code
  send({ type: 'join', room: code })
}

export function leaveRoom() {
  send({ type: 'leave' })
  state.code = state.room = null
  state.chat.room = []
  state.chat.unread.room = 0
  chooseGame(null)
  setRoomInUrl(null)
}

export const sendChat = (channel, text) => send({ type: 'chat', channel, text })
export const challenge = (to, game, turnSeconds) => send({ type: 'challenge', to, game, turnSeconds })
export const replyChallenge = (id, accept) => send({ type: 'challenge_reply', id, accept })
export const cancelChallenge = (id) => send({ type: 'challenge_cancel', id })

export const move = (r, c) => send({ type: 'move', r, c })
export const movePiece = (fr, fc, tr, tc) => send({ type: 'move_piece', fr, fc, tr, tc })
export const placeShips = (ships) => send({ type: 'place_ships', ships })
export const placeRandom = () => send({ type: 'place_ships', random: true })
export const fire = (r, c) => send({ type: 'fire', r, c })
export const rollDice = () => send({ type: 'roll' })
export const moveHorse = (horse, jump = false) => send({ type: 'move_horse', horse, jump })
export const undo = () => send({ type: 'undo' })
export const restart = () => send({ type: 'restart' })
export const passTurn = () => send({ type: 'pass' })
export const respond = (accept) => send({ type: 'respond', accept })
export const toggleReady = () => send({ type: 'ready' })