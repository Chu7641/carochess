// Âm thanh (Web Audio API) và thông báo trình duyệt (Notification API) cho sự kiện trong ván.
import { reactive } from 'vue'

function loadBool(key, fallback) {
  try {
    const v = localStorage.getItem(key)
    if (v === '1') return true
    if (v === '0') return false
    return fallback
  } catch {
    return fallback
  }
}

function saveBool(key, on) {
  try {
    localStorage.setItem(key, on ? '1' : '0')
  } catch { /* chế độ ẩn danh: bỏ qua */ }
}

const canNotify = typeof window !== 'undefined' && 'Notification' in window

export const alerts = reactive({
  sound: loadBool('caro.sound', true),
  notify: canNotify && loadBool('caro.notify', false),
  canNotify,
})

export function setSound(on) {
  alerts.sound = !!on
  saveBool('caro.sound', alerts.sound)
}

export async function setNotify(on) {
  if (!on) {
    alerts.notify = false
    saveBool('caro.notify', false)
    return true
  }
  if (!canNotify) {
    alerts.notify = false
    return false
  }
  if (Notification.permission === 'granted') {
    alerts.notify = true
    saveBool('caro.notify', true)
    return true
  }
  if (Notification.permission === 'denied') {
    alerts.notify = false
    saveBool('caro.notify', false)
    return false
  }
  try {
    const perm = await Notification.requestPermission()
    const ok = perm === 'granted'
    alerts.notify = ok
    saveBool('caro.notify', ok)
    return ok
  } catch {
    alerts.notify = false
    saveBool('caro.notify', false)
    return false
  }
}

let audioCtx = null

function getContext() {
  if (typeof window === 'undefined') return null
  if (!audioCtx) {
    const Ctx = window.AudioContext || window.webkitAudioContext
    if (!Ctx) return null
    audioCtx = new Ctx()
  }
  if (audioCtx.state === 'suspended') {
    audioCtx.resume().catch(() => {})
  }
  return audioCtx
}

function playNotes(notes) {
  if (!alerts.sound) return
  try {
    const ctx = getContext()
    if (!ctx) return
    const now = ctx.currentTime
    for (const [freq, start, dur, vol = 0.12] of notes) {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(freq, now + start)
      gain.gain.setValueAtTime(vol, now + start)
      gain.gain.exponentialRampToValueAtTime(0.001, now + start + dur)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(now + start)
      osc.stop(now + start + dur)
    }
  } catch {
    // Trình duyệt chặn tự động phát trước khi người dùng tương tác: bỏ qua lặng lẽ.
  }
}

export function playTurn() {
  playNotes([[587.3, 0, 0.09, 0.1], [880, 0.08, 0.14, 0.12]])
}

export function playChat() {
  playNotes([[659.3, 0, 0.09, 0.08]])
}

export function playChallenge() {
  playNotes([[523.3, 0, 0.1, 0.11], [659.3, 0.1, 0.1, 0.11], [784, 0.2, 0.15, 0.12]])
}

export function playResult(outcome) {
  if (outcome === 'win') {
    playNotes([[523.3, 0, 0.14, 0.12], [784, 0.14, 0.2, 0.13]])
  } else if (outcome === 'lose') {
    playNotes([[440, 0, 0.14, 0.11], [311.1, 0.14, 0.2, 0.11]])
  } else {
    playNotes([[493.9, 0, 0.22, 0.1]])
  }
}

export function notifyBrowser(title, body = '') {
  if (!alerts.notify || !canNotify) return
  if (typeof document === 'undefined' || !document.hidden) return
  if (Notification.permission !== 'granted') return
  try {
    const n = new Notification(title, body ? { body } : undefined)
    n.onclick = () => {
      window.focus()
      n.close()
    }
  } catch {
    // Bỏ qua nếu trình duyệt không cho hiện thông báo.
  }
}
