<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { replyChallenge, state } from '../game.js'
import { GAMES, TURN_OPTIONS } from '../games.js'

// Lời thách đấu gửi tới mình, hiện ở mọi màn (đặt một lần trong App.vue).
const now = ref(Date.now())
let ticker = null
onMounted(() => { ticker = setInterval(() => { now.value = Date.now() }, 500) })
onUnmounted(() => clearInterval(ticker))

const game = (id) => GAMES.find((g) => g.id === id)
const turnLabel = (s) => TURN_OPTIONS.find((t) => t.value === s)?.label ?? `${s} giây`
const left = (c) => Math.max(0, Math.ceil((c.expiresAt - now.value) / 1000))
const visible = computed(() => state.challenges.filter((c) => left(c) > 0))

// Đang ngồi trong một ván đấu người đang diễn ra thì không nhận được (máy chủ cũng chặn).
const busy = computed(() => {
  const r = state.code ? state.room : null
  return !!(r && r.mode === 'pvp' && r.you && r.started && r.winner === 0 && !r.waiting)
})
</script>

<template>
  <div v-if="visible.length" class="challenge-stack" role="status">
    <div v-for="c in visible" :key="c.id" class="challenge-card card">
      <div class="challenge-title">
        ⚔️ <strong>{{ c.from }}</strong> thách bạn chơi
        <strong>{{ game(c.game)?.icon }} {{ game(c.game)?.name ?? c.game }}</strong>
      </div>
      <div class="small muted">Mỗi lượt: {{ turnLabel(c.turnSeconds) }} · còn {{ left(c) }} giây</div>
      <p v-if="busy" class="small challenge-busy">Bạn đang trong một ván đấu, xong ván mới nhận được.</p>
      <div class="challenge-btns">
        <button class="btn green small" :disabled="busy" @click="replyChallenge(c.id, true)">Nhận</button>
        <button class="btn small" @click="replyChallenge(c.id, false)">Từ chối</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.challenge-stack {
  position: fixed;
  top: 64px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 45;
  display: grid;
  gap: 8px;
  width: min(380px, calc(100vw - 32px));
}
.challenge-card { display: grid; gap: 6px; border-left: 5px solid var(--accent); box-shadow: 0 10px 30px rgb(0 0 0 / 0.25); }
.challenge-busy { margin: 0; color: var(--red); }
.challenge-btns { display: flex; gap: 8px; justify-content: flex-end; }
</style>
