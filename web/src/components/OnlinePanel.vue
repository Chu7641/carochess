<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { cancelChallenge, challenge, state } from '../game.js'
import { GAMES, TURN_OPTIONS } from '../games.js'

// Danh sách người đang online + thách đấu; mở từ thanh công cụ của sảnh.
const emit = defineEmits(['close'])
const ROOM_GAMES = GAMES.filter((g) => g.kind === 'room')
const gameName = (id) => GAMES.find((g) => g.id === id)?.name ?? id

const target = ref(null)  // tên người đang mở ô thách đấu
const form = ref({ game: 'caro', turnSeconds: 30 })

const me = computed(() => state.user?.username)
const users = computed(() => {
  // mình lên đầu, rồi theo tên
  return [...state.online].sort((a, b) => (b.name === me.value) - (a.name === me.value))
})

function statusText(u) {
  if (u.status === 'playing') return `Đang chơi ${gameName(u.game)}`
  if (u.status === 'waiting') return `Trong phòng ${gameName(u.game)}`
  if (u.status === 'bot') return `Đấu máy ${gameName(u.game)}`
  if (u.status === 'watching') return `Đang xem ${gameName(u.game)}`
  return 'Rảnh'
}

const pendingTo = (name) => state.outgoing.find((c) => c.to === name)

function openForm(name) {
  target.value = target.value === name ? null : name
}

function send() {
  challenge(target.value, form.value.game, form.value.turnSeconds)
  target.value = null
}

function onKey(e) {
  if (e.key === 'Escape') emit('close')
}
onMounted(() => window.addEventListener('keydown', onKey))
onUnmounted(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <aside class="online-panel card" aria-label="Người đang online">
    <div class="online-head">
      <h2>👥 Đang online ({{ users.length }})</h2>
      <button class="online-close" title="Đóng" @click="emit('close')">✕</button>
    </div>

    <ul class="online-list">
      <li v-for="u in users" :key="u.name" class="online-item">
        <div class="online-row">
          <span class="online-dot" :class="`online-${u.status}`"></span>
          <span class="online-name">
            {{ u.name }} <em v-if="u.name === me" class="small muted">(bạn)</em>
          </span>
          <span class="online-status small muted">{{ statusText(u) }}</span>
        </div>

        <div v-if="u.name !== me" class="online-actions">
          <template v-if="pendingTo(u.name)">
            <span class="small muted">Đang chờ trả lời…</span>
            <button class="btn small" @click="cancelChallenge(pendingTo(u.name).id)">Hủy</button>
          </template>
          <button v-else-if="u.status !== 'playing'" class="btn small blue" @click="openForm(u.name)">
            Thách đấu
          </button>
        </div>

        <form v-if="target === u.name" class="online-form" @submit.prevent="send">
          <div class="segmented online-seg">
            <button v-for="g in ROOM_GAMES" :key="g.id" type="button"
                    :class="{ active: form.game === g.id }" @click="form.game = g.id">
              {{ g.icon }} {{ g.name }}
            </button>
          </div>
          <div class="segmented online-seg">
            <button v-for="t in TURN_OPTIONS" :key="t.value" type="button"
                    :class="{ active: form.turnSeconds === t.value }" @click="form.turnSeconds = t.value">
              {{ t.label }}
            </button>
          </div>
          <div class="online-form-btns">
            <button type="submit" class="btn green small">Gửi lời thách</button>
            <button type="button" class="btn small" @click="target = null">Thôi</button>
          </div>
        </form>
      </li>
    </ul>
    <p v-if="users.length <= 1" class="small muted">Chưa có ai khác đang online.</p>
  </aside>
</template>

<style scoped>
.online-panel {
  position: fixed;
  top: 64px;
  right: 16px;
  bottom: 16px;
  width: min(360px, calc(100vw - 32px));
  z-index: 35;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow-y: auto;
  box-shadow: 0 10px 30px rgb(0 0 0 / 0.25);
}
.online-head { display: flex; align-items: center; justify-content: space-between; }
.online-head h2 { margin: 0; font-size: 1.05rem; }
.online-close { border: none; background: none; color: var(--muted); font-size: 1.1rem; cursor: pointer; }
.online-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.online-item { border: 1px solid var(--panel-border); border-radius: 10px; padding: 8px 10px; display: grid; gap: 6px; }
.online-row { display: flex; align-items: center; gap: 8px; min-width: 0; }
.online-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
.online-status { white-space: nowrap; }
.online-dot { width: 9px; height: 9px; border-radius: 50%; flex: none; background: var(--green); }
.online-playing { background: var(--red); }
.online-waiting, .online-bot { background: var(--accent); }
.online-watching { background: var(--blue); }
.online-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; }
.online-form { display: grid; gap: 6px; }
.online-seg { flex-wrap: wrap; }
.online-form-btns { display: flex; gap: 8px; justify-content: flex-end; }
</style>
