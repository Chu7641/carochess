<script setup>
import { reactive } from 'vue'
import { createRoom, state } from '../../game.js'
import { TURN_OPTIONS } from '../../games.js'

defineProps({
  info: { type: Object, default: () => ({ canguaLevels: [] }) },
})

const emit = defineEmits(['created'])

const bot = reactive({ bots: 3, level: 1 })
const pvp = reactive({ players: 2, turnSeconds: 30 })

function startBot() {
  createRoom({
    game: 'cangua',
    mode: 'bot',
    bots: bot.bots,
    level: bot.level,
  })
  emit('created')
}

function startPvp() {
  createRoom({
    game: 'cangua',
    mode: 'pvp',
    players: pvp.players,
    turnSeconds: pvp.turnSeconds,
  })
  emit('created')
}
</script>

<template>
  <div class="create-forms">
    <div class="card subcard">
      <h2>🤖 Đấu với máy</h2>
      <div class="field">
        <span>Số đối thủ máy</span>
        <div class="segmented">
          <button :class="{ active: bot.bots === 1 }" @click="bot.bots = 1">1 máy</button>
          <button :class="{ active: bot.bots === 2 }" @click="bot.bots = 2">2 máy</button>
          <button :class="{ active: bot.bots === 3 }" @click="bot.bots = 3">3 máy</button>
        </div>
      </div>
      <div class="field">
        <span>Độ khó</span>
        <div class="segmented">
          <button
            v-for="level in info.canguaLevels?.length ? info.canguaLevels : [
              { id: 0, name: 'Dễ' },
              { id: 1, name: 'Vừa' },
              { id: 2, name: 'Khó' }
            ]"
            :key="level.id"
            :class="{ active: bot.level === level.id }"
            @click="bot.level = level.id"
          >
            {{ level.name }}
          </button>
        </div>
      </div>
      <button class="btn green block" :disabled="!state.connected" @click="startBot">
        Bắt đầu ván cờ cá ngựa
      </button>
    </div>

    <div class="card subcard">
      <h2>👥 Đấu người qua LAN</h2>
      <div class="field">
        <span>Số người chơi</span>
        <div class="segmented">
          <button :class="{ active: pvp.players === 2 }" @click="pvp.players = 2">2 người</button>
          <button :class="{ active: pvp.players === 3 }" @click="pvp.players = 3">3 người</button>
          <button :class="{ active: pvp.players === 4 }" @click="pvp.players = 4">4 người</button>
        </div>
      </div>
      <div class="field">
        <span>Mỗi lượt</span>
        <div class="segmented">
          <button
            v-for="opt in TURN_OPTIONS"
            :key="opt.value"
            :class="{ active: pvp.turnSeconds === opt.value }"
            @click="pvp.turnSeconds = opt.value"
          >
            {{ opt.label }}
          </button>
        </div>
      </div>
      <button class="btn blue block" :disabled="!state.connected" @click="startPvp">
        Tạo phòng cờ cá ngựa
      </button>
    </div>
  </div>
</template>

<style scoped>
.create-forms { display: grid; gap: 14px; }
.subcard { background: var(--bg); border: 1px solid var(--panel-border); }
</style>
