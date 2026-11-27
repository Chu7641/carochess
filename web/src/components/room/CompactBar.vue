<script setup>
import { setCompact } from '../../game.js'

// Dòng trạng thái của chế độ gọn; chỉ hiện khi <body> có class compact-mode (xem style.css).
defineProps({
  status: { type: Object, required: true }, // {text, tone}
  turnLeft: { type: Number, default: null },
})

function expand(event) {
  // Trong cửa sổ nhỏ (Picture-in-Picture / popup) thì đóng cửa sổ đó; ở tab thường thì thoát chế độ gọn.
  const win = event.currentTarget.ownerDocument.defaultView
  if (win !== window || new URLSearchParams(win.location.search).get('compact') === '1') win.close()
  else setCompact(false)
}
</script>

<template>
  <div class="compact-bar">
    <span class="compact-status" :class="status.tone">{{ status.text }}</span>
    <span v-if="turnLeft != null" class="compact-clock" :class="{ low: turnLeft <= 10 }">⏱ {{ turnLeft }}s</span>
    <slot />
    <button class="btn small" title="Trở lại giao diện đầy đủ" @click="expand">⤢ Phóng to</button>
  </div>
</template>

<style scoped>
/* Ẩn/hiện theo body.compact-mode nằm trong style.css (":global(...) .x" của Vue scoped bị dịch sai thành body{display:flex}). */
.compact-bar { align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 4px; }
.compact-status { flex: 1; min-width: 0; font-weight: 700; font-size: 0.9rem; }
.compact-status.green { color: var(--green); }
.compact-status.red { color: var(--red); }
.compact-status.blue { color: var(--blue); }
.compact-status.muted { color: var(--muted); }
.compact-clock { font-weight: 700; font-variant-numeric: tabular-nums; }
.compact-clock.low { color: var(--red); }
</style>
