<script setup>
import { computed } from 'vue'

const props = defineProps({
  value: { type: Number, default: null },
  showFace: { type: Boolean, default: false },
  color: { type: Number, default: 1 },
  canRoll: { type: Boolean, default: false },
})

const emit = defineEmits(['roll'])

// Vị trí chấm của 6 mặt xúc xắc trên lưới 3×3 (chỉ số 0..8).
const DICE_PIPS = {
  1: [4],
  2: [2, 6],
  3: [2, 4, 6],
  4: [0, 2, 6, 8],
  5: [0, 2, 4, 6, 8],
  6: [0, 2, 3, 5, 6, 8],
}

const clickable = computed(() => props.canRoll && !props.showFace)

function onClick() {
  if (clickable.value) emit('roll')
}
</script>

<template>
  <button
    type="button"
    class="cg-dice"
    :class="[
      `cg-dice-c${color || 1}`,
      {
        'cg-dice-clickable': clickable,
        'cg-dice-invite': clickable,
      },
    ]"
    :disabled="!clickable"
    :aria-label="showFace ? `Xúc xắc ${value}` : (clickable ? 'Bấm để đổ xúc xắc' : 'Chờ đổ xúc xắc')"
    :title="clickable ? 'Bấm để đổ xúc xắc' : undefined"
    @click="onClick"
  >
    <template v-if="showFace && value >= 1 && value <= 6">
      <span
        v-for="slot in 9"
        :key="slot"
        class="cg-pip"
        :class="{ 'cg-pip-on': DICE_PIPS[value].includes(slot - 1) }"
      ></span>
    </template>
    <span v-else class="cg-dice-idle">?</span>
  </button>
</template>

<style scoped>
.cg-dice {
  width: 62px;
  height: 62px;
  flex: none;
  border-radius: 12px;
  background: var(--panel);
  border: 2px solid var(--panel-border);
  box-shadow: 0 3px 8px rgb(0 0 0 / 0.16);
  padding: 8px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  grid-template-rows: repeat(3, 1fr);
  place-items: center;
  cursor: default;
  user-select: none;
  transition: transform 0.15s, box-shadow 0.15s;
}

.cg-dice.cg-dice-clickable {
  cursor: pointer;
}

.cg-dice.cg-dice-clickable:hover {
  transform: translateY(-2px) scale(1.04);
  box-shadow: 0 5px 12px rgb(0 0 0 / 0.24);
}

.cg-dice.cg-dice-clickable:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.cg-dice.cg-dice-invite {
  animation: cg-dice-invite-pulse 1.7s ease-in-out infinite;
}

/* Màu theo 4 đội */
.cg-dice.cg-dice-c1 { background: #d64541; border-color: #a8322f; }
.cg-dice.cg-dice-c2 { background: #2e9e5b; border-color: #1f7442; }
.cg-dice.cg-dice-c3 { background: #e0a81c; border-color: #b08313; }
.cg-dice.cg-dice-c4 { background: #3474c4; border-color: #245797; }

.cg-pip {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: transparent;
}

.cg-dice-c1 .cg-pip.cg-pip-on,
.cg-dice-c2 .cg-pip.cg-pip-on,
.cg-dice-c4 .cg-pip.cg-pip-on {
  background: #fff;
  box-shadow: inset 0 1px 2px rgb(0 0 0 / 0.3);
}

.cg-dice-c3 .cg-pip.cg-pip-on {
  background: #2b2a27;
  box-shadow: inset 0 1px 2px rgb(255 255 255 / 0.3);
}

.cg-dice-idle {
  grid-column: 1 / 4;
  grid-row: 1 / 4;
  font-size: 1.55rem;
  font-weight: 800;
  line-height: 1;
}

.cg-dice-c1 .cg-dice-idle,
.cg-dice-c2 .cg-dice-idle,
.cg-dice-c4 .cg-dice-idle { color: #fff; }
.cg-dice-c3 .cg-dice-idle { color: #2b2a27; }

@keyframes cg-dice-invite-pulse {
  0%, 100% { transform: translateY(0) scale(1); }
  50%      { transform: translateY(-2px) scale(1.04); }
}

@media (prefers-reduced-motion: reduce) {
  .cg-dice.cg-dice-invite {
    animation: none;
  }
}
</style>
