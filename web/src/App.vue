<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { checkSession, chooseGame, joinRoom, logout, showInfo, state, ui } from './game.js'
import { alerts, setNotify, setSound } from './alerts.js'
import { TITLES } from './games.js'
import LoginView from './components/LoginView.vue'
import HubView from './components/HubView.vue'
import GameView from './components/GameView.vue'
import GoGameView from './components/GoGameView.vue'
import XiangqiGameView from './components/XiangqiGameView.vue'
import MinesweeperView from './components/MinesweeperView.vue'
import SudokuView from './components/SudokuView.vue'
import BattleshipGameView from './components/BattleshipGameView.vue'
import CanguaGameView from './components/CanguaGameView.vue'
import LeaderboardView from './components/LeaderboardView.vue'
import AdminView from './components/AdminView.vue'
import PasswordView from './components/PasswordView.vue'
import ChatWidget from './components/ChatWidget.vue'
import ChallengeToasts from './components/ChallengeToasts.vue'

// Link mời dạng /?room=ABCD: vào thẳng phòng đó ngay khi đăng nhập xong.
const invite = new URLSearchParams(location.search).get('room')

// Chế độ gọn chỉ áp dụng khi đang trong phòng (hải chiến: xếp tàu xong mới thu nhỏ).
const compactActive = computed(() => {
  const r = state.code ? state.room : null
  return !!(ui.compact && r && !(r.game === 'battleship' && r.phase === 'placing'))
})
watch(compactActive, (on) => document.body.classList.toggle('compact-mode', on), { immediate: true })
watch(() => state.user, (user) => {
  if (user && invite && !state.code) {
    joinRoom(invite)
  }
})

const ELO_LABELS = [
  ['caro', 'Cờ caro'],
  ['go', 'Cờ vây'],
  ['xiangqi', 'Cờ tướng'],
  ['battleship', 'Hải chiến'],
  ['cangua', 'Cờ cá ngựa'],
]

const displayElo = computed(() => {
  const u = state.user
  if (!u) return 0
  if (state.code && state.room?.game) {
    return u.elos?.[state.room.game] ?? u.elo ?? 1000
  }
  const vals = u.elos ? Object.values(u.elos) : []
  return vals.length ? Math.max(...vals) : (u.elo ?? 1000)
})

const eloTitle = computed(() => {
  const u = state.user
  if (!u) return ''
  if (state.code && state.room?.game) {
    const name = ELO_LABELS.find(([k]) => k === state.room.game)?.[1] || state.room.game
    return `Điểm elo ${name}`
  }
  if (!u.elos) return 'Điểm elo'
  return ELO_LABELS.map(([k, label]) => `${label}: ${u.elos[k] ?? 1000}`).join(' · ')
})

const alertMenuOpen = ref(false)
const alertWrapRef = ref(null)

async function onToggleNotify(e) {
  const want = e.target.checked
  const ok = await setNotify(want)
  if (want && !ok) {
    e.target.checked = false
    showInfo('Trình duyệt không cho phép hiện thông báo.')
  }
}

function onDocClick(e) {
  if (alertMenuOpen.value && alertWrapRef.value && !alertWrapRef.value.contains(e.target)) {
    alertMenuOpen.value = false
  }
}

function onKeydown(e) {
  if (e.key === 'Escape' && alertMenuOpen.value) {
    alertMenuOpen.value = false
  }
}

onMounted(() => {
  checkSession()
  document.addEventListener('click', onDocClick)
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <header class="topbar">
    <h1>
      <button v-if="state.user && state.game && !state.code" class="back"
              title="Về sảnh chung" @click="chooseGame(null)">←</button>
      {{ TITLES[state.code ? state.room?.game : state.game] ?? 'KHÔNG GIAN LÀM VIỆC' }}
    </h1>
    <div v-if="state.user" class="who">
      <button v-if="state.user.isAdmin && state.game !== 'admin' && !state.code" class="btn small"
              @click="chooseGame('admin')">Quản trị</button>
      <span class="conn" :class="{ off: !state.connected }"
            :title="state.connected ? 'Đã kết nối' : 'Đang kết nối lại…'"></span>
      <button class="name" :disabled="!!state.code" title="Đổi mật khẩu"
              @click="chooseGame('password')">{{ state.user.username }}</button>
      <div ref="alertWrapRef" class="alert-wrap">
        <button
          type="button"
          class="alert-icon-btn"
          :title="alerts.sound ? 'Tắt âm thanh' : 'Bật âm thanh'"
          :aria-label="alerts.sound ? 'Tắt âm thanh' : 'Bật âm thanh'"
          @click="setSound(!alerts.sound)"
        >
          {{ alerts.sound ? '🔔' : '🔕' }}
        </button>
        <button
          type="button"
          class="alert-icon-btn"
          title="Cài đặt âm thanh và thông báo"
          aria-label="Cài đặt âm thanh và thông báo"
          @click="alertMenuOpen = !alertMenuOpen"
        >
          ⚙
        </button>
        <div v-if="alertMenuOpen" class="card alert-menu" role="menu">
          <label class="alert-option">
            <input type="checkbox" :checked="alerts.sound" @change="setSound($event.target.checked)" />
            <span>Âm thanh</span>
          </label>
          <label v-if="alerts.canNotify" class="alert-option">
            <input type="checkbox" :checked="alerts.notify" @change="onToggleNotify" />
            <span>Thông báo khi ở tab khác</span>
          </label>
        </div>
      </div>
      <span class="elo" :title="eloTitle">{{ displayElo }} elo</span>
      <span v-if="state.user.isAdmin" class="badge">Admin</span>
      <button class="btn small" @click="logout">Đăng xuất</button>
    </div>
  </header>
  <main>
    <div v-if="!state.checked" class="loading muted">Đang tải…</div>
    <LoginView v-else-if="!state.user" />

    <!-- ĐANG Ở TRONG PHÒNG -->
    <template v-else-if="state.code">
      <div v-if="!state.room" class="loading muted">Đang vào phòng {{ state.code }}…</div>
      <GameView v-else-if="state.room.game === 'caro'" />
      <GoGameView v-else-if="state.room.game === 'go'" />
      <XiangqiGameView v-else-if="state.room.game === 'xiangqi'" />
      <BattleshipGameView v-else-if="state.room.game === 'battleship'" />
      <CanguaGameView v-else-if="state.room.game === 'cangua'" />
    </template>

    <!-- CÁC MÀN HÌNH RIÊNG BIỆT -->
    <MinesweeperView v-else-if="state.game === 'minesweeper'" />
    <SudokuView v-else-if="state.game === 'sudoku'" />
    <LeaderboardView v-else-if="state.game === 'leaderboard'" />
    <AdminView v-else-if="state.game === 'admin' && state.user.isAdmin" />
    <PasswordView v-else-if="state.game === 'password'" />

    <!-- SẢNH CHUNG -->
    <HubView v-else />
  </main>
  <ChatWidget v-if="state.user" />
  <ChallengeToasts v-if="state.user" />
  <Transition name="toast">
    <div
      v-if="state.error"
      class="toast"
      :class="{ 'toast-info': state.errorType === 'info' }"
      :role="state.errorType === 'info' ? 'status' : 'alert'"
    >
      {{ state.error }}
    </div>
  </Transition>
</template>

<style scoped>
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 20px;
  background: var(--title);
  color: #fff5de;
}
h1 { margin: 0; font-size: 1.2rem; letter-spacing: 0.04em; display: flex; align-items: center; gap: 10px; }
.back {
  border: 0; background: rgb(255 255 255 / 0.12); color: inherit;
  border-radius: 8px; width: 32px; height: 32px; cursor: pointer; font-size: 1.1rem;
}
.who { display: flex; align-items: center; gap: 10px; font-size: 0.9rem; min-width: 0; }
.who .btn { padding: 6px 10px; }
.conn { width: 9px; height: 9px; border-radius: 50%; background: #2fae62; flex: none; }
.conn.off { background: #e0786c; }
.name {
  border: 0; background: none; color: inherit; font: inherit; cursor: pointer;
  padding: 0; text-decoration: underline dotted; text-underline-offset: 3px;
}
.name:disabled { cursor: default; text-decoration: none; }
.elo { color: #e8d9b8; font-size: 0.8rem; white-space: nowrap; }
.badge { background: var(--accent); color: #2b2a27; border-radius: 6px; padding: 1px 6px; font-size: 0.75rem; font-weight: 700; }
main { padding: 16px; max-width: 1280px; margin: 0 auto; }
.loading { text-align: center; padding: 60px 0; }
.toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  background: var(--red);
  color: #fff;
  padding: 10px 18px;
  border-radius: 10px;
  box-shadow: 0 6px 20px rgb(0 0 0 / 0.25);
  max-width: calc(100vw - 32px);
}
.toast.toast-info {
  background: var(--panel);
  color: var(--text);
  border: 1px solid var(--panel-border);
  border-left: 4px solid var(--blue);
}
.alert-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.alert-icon-btn {
  border: 0;
  background: rgb(255 255 255 / 0.12);
  color: inherit;
  border-radius: 6px;
  width: 28px;
  height: 28px;
  padding: 0;
  cursor: pointer;
  display: grid;
  place-items: center;
  font-size: 0.9rem;
}
.alert-icon-btn:hover {
  background: rgb(255 255 255 / 0.22);
}
.alert-menu {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 60;
  min-width: 220px;
  padding: 10px 12px;
  color: var(--text);
  display: grid;
  gap: 8px;
  box-shadow: 0 8px 22px rgb(0 0 0 / 0.25);
}
.alert-option {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.85rem;
  cursor: pointer;
  white-space: nowrap;
}
.toast-enter-active, .toast-leave-active { transition: opacity 0.2s, transform 0.2s; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translate(-50%, 10px); }
@media (max-width: 560px) {
  h1 { font-size: 1rem; }
  .who > .name { max-width: 90px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
}
</style>
