<script setup>
import { state } from '../game.js'
import GameView from './GameView.vue'
import GoGameView from './GoGameView.vue'
import XiangqiGameView from './XiangqiGameView.vue'
import BattleshipGameView from './BattleshipGameView.vue'
import CanguaGameView from './CanguaGameView.vue'

// Nội dung cửa sổ nhỏ (Picture-in-Picture): đúng màn chơi đang mở, hiển thị ở chế độ gọn.
</script>

<template>
  <main class="mini-room">
    <template v-if="state.code && state.room">
      <GameView v-if="state.room.game === 'caro'" />
      <GoGameView v-else-if="state.room.game === 'go'" />
      <XiangqiGameView v-else-if="state.room.game === 'xiangqi'" />
      <BattleshipGameView v-else-if="state.room.game === 'battleship'" />
      <CanguaGameView v-else-if="state.room.game === 'cangua'" />
    </template>
    <p v-else class="muted mini-empty">Bạn không còn ở trong phòng nào. Có thể đóng cửa sổ này.</p>
  </main>
</template>

<style scoped>
.mini-room { padding: 4px; }
.mini-empty { text-align: center; padding: 24px 8px; }
</style>
