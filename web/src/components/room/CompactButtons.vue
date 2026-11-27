<script setup>
import { setCompact } from '../../game.js'
import { openMiniWindow } from '../../compact.js'

// Hai nút ở thanh bên mỗi màn chơi: thu nhỏ trong tab này, hoặc mở cửa sổ nhỏ nổi riêng.
defineProps({ blocked: { type: String, default: '' } }) // lý do chưa thu nhỏ được (vd đang xếp tàu)
</script>

<template>
  <div class="compact-buttons">
    <template v-if="!blocked">
      <button class="btn small" title="Chỉ còn bàn cờ, thu cửa sổ vào góc màn hình" @click="setCompact(true)">
        🗗 Thu nhỏ
      </button>
      <button class="btn small" title="Mở bàn cờ trong một cửa sổ nhỏ riêng" @click="openMiniWindow">
        ⧉ Cửa sổ nhỏ
      </button>
    </template>
    <span v-else class="small muted">{{ blocked }}</span>
  </div>
</template>

<style scoped>
.compact-buttons { display: flex; gap: 8px; flex-wrap: wrap; }
.compact-buttons .btn { flex: 1; }
</style>
