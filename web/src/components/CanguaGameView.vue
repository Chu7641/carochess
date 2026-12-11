<script setup>
import { computed, ref, watch } from 'vue'
import { leaveRoom, moveHorse, rollDice, showInfo, toggleReady } from '../game.js'
import { useRoomView } from '../room.js'
import PlayerList from './room/PlayerList.vue'
import InviteBox from './room/InviteBox.vue'
import ResultPopup from './room/ResultPopup.vue'
import CompactBar from './room/CompactBar.vue'
import CompactButtons from './room/CompactButtons.vue'

const COLOR_META = {
  1: { name: 'Đỏ', short: 'Đ', dot: 'red' },
  2: { name: 'Xanh lá', short: 'L', dot: 'green' },
  3: { name: 'Vàng', short: 'V', dot: 'yellow' },
  4: { name: 'Xanh dương', short: 'X', dot: 'blue' },
}

const RANK_LABELS = ['Nhất', 'Nhì', 'Ba', 'Bét']

// 52 ô đường đua chính (tọa độ 0..14).
const TRACK_CELLS = [
  [6, 1], [6, 2], [6, 3], [6, 4], [6, 5],
  [5, 6], [4, 6], [3, 6], [2, 6], [1, 6], [0, 6],
  [0, 7], [0, 8],
  [1, 8], [2, 8], [3, 8], [4, 8], [5, 8],
  [6, 9], [6, 10], [6, 11], [6, 12], [6, 13], [6, 14],
  [7, 14], [8, 14],
  [8, 13], [8, 12], [8, 11], [8, 10], [8, 9],
  [9, 8], [10, 8], [11, 8], [12, 8], [13, 8], [14, 8],
  [14, 7], [14, 6],
  [13, 6], [12, 6], [11, 6], [10, 6], [9, 6],
  [8, 5], [8, 4], [8, 3], [8, 2], [8, 1], [8, 0],
  [7, 0], [6, 0],
]

const START_CELL_COLOR = { 0: 1, 13: 2, 26: 3, 39: 4 }
const DOOR_CELL_COLOR = { 50: 1, 11: 2, 24: 3, 37: 4 }

const HOME_LANES = [
  { color: 1, cells: [[7, 1], [7, 2], [7, 3], [7, 4], [7, 5], [7, 6]] },
  { color: 2, cells: [[1, 7], [2, 7], [3, 7], [4, 7], [5, 7], [6, 7]] },
  { color: 3, cells: [[7, 13], [7, 12], [7, 11], [7, 10], [7, 9], [7, 8]] },
  { color: 4, cells: [[13, 7], [12, 7], [11, 7], [10, 7], [9, 7], [8, 7]] },
]

const YARD_SPOTS = [
  { color: 1, cells: [[1, 1], [1, 4], [4, 1], [4, 4]] },
  { color: 2, cells: [[1, 10], [1, 13], [4, 10], [4, 13]] },
  { color: 3, cells: [[10, 10], [10, 13], [13, 10], [13, 13]] },
  { color: 4, cells: [[10, 1], [10, 4], [13, 1], [13, 4]] },
]

// Vị trí chấm của mặt xúc xắc 1..6 trên lưới 3×3 (chỉ số 0..8).
const DICE_PIPS = {
  1: [4],
  2: [2, 6],
  3: [2, 4, 6],
  4: [0, 2, 6, 8],
  5: [0, 2, 4, 6, 8],
  6: [0, 2, 3, 5, 6, 8],
}

const {
  room,
  you,
  isBot,
  playing,
  needReady,
  iAmReady,
  turnLeft,
  inviteLink,
  copied,
  copyLink,
  player,
  handleNewGame,
  result,
  closeResult,
} = useRoomView({
  sideName: (s) => COLOR_META[s]?.name || `Bên ${s}`,
  resultTitle: (r, me) => {
    const ranks = r.ranks || []
    const detail = ranks
      .map((c, idx) => `${idx + 1}. ${r.players?.[String(c)]?.name || COLOR_META[c]?.name} (${COLOR_META[c]?.name})`)
      .join(' · ')
    if (me == null) {
      const first = ranks[0]
      const name = r.players?.[String(first)]?.name || COLOR_META[first]?.name
      return { title: `🏆 ${name} về nhất!`, tone: 'info', detail }
    }
    const idx = ranks.indexOf(me)
    if (idx === 0) return { title: '🥇 Bạn về nhất!', tone: 'win', detail }
    if (idx === 1) return { title: '🥈 Bạn về nhì', tone: 'info', detail }
    if (idx === 2) return { title: '🥉 Bạn về ba', tone: 'info', detail }
    return { title: 'Bạn về bét', tone: 'lose', detail }
  },
})

const rolling = ref(false)
let rollTimer = null

watch(() => [room.value?.dice, room.value?.log?.length], ([dice]) => {
  if (!dice) return
  rolling.value = true
  clearTimeout(rollTimer)
  rollTimer = setTimeout(() => { rolling.value = false }, 260)
})

// Xúc xắc hiện số (màu người vừa đổ) khi đang chọn ngựa.
// Đổ ra mà không đi được (mất lượt / phải đổ lại): chỉ lóe số ~1,2 giây rồi về "?".
// Đi xong (kể cả được thêm lượt vì đổ 6) thì về "?" màu đội tới lượt.
const flashFace = ref(false)
let flashTimer = null
watch(() => [room.value?.dice, room.value?.log?.length], () => {
  const r = room.value
  clearTimeout(flashTimer)
  flashFace.value = !!r?.dice && !r.diceUsed && r.phase === 'roll'
  if (flashFace.value) flashTimer = setTimeout(() => { flashFace.value = false }, 1200)
})
const showDiceFace = computed(() =>
  !!room.value?.dice && !room.value.diceUsed && (room.value.phase === 'move' || flashFace.value)
)
const diceColor = computed(() =>
  showDiceFace.value && room.value?.diceColor ? room.value.diceColor : room.value?.current
)

watch(() => room.value?.notice, (notice) => {
  if (notice && !room.value?.winner) showInfo(notice)
})

const activeColors = computed(() => room.value?.activeColors || [1, 2, 3, 4])
const seatedCount = computed(() =>
  activeColors.value.filter((c) => room.value?.players?.[String(c)] != null).length
)
const iAmAbandoned = computed(() =>
  you.value != null && !!room.value?.abandoned?.includes(you.value)
)
const canRoll = computed(() =>
  playing.value && you.value != null && !iAmAbandoned.value &&
  room.value?.current === you.value && room.value?.phase === 'roll'
)
const canMove = computed(() =>
  playing.value && you.value != null && !iAmAbandoned.value &&
  room.value?.current === you.value && room.value?.phase === 'move'
)

function onLeaveRoom() {
  if (!isBot.value && playing.value && you.value != null && !iAmAbandoned.value) {
    if (!confirm('Ván đang diễn ra. Rời phòng giữa ván sẽ bị tính bỏ cuộc (trừ elo). Tiếp tục?')) {
      return
    }
  }
  leaveRoom()
}

const legalMoves = computed(() => room.value?.legalMoves || [])
const movableSet = computed(() => new Set(legalMoves.value.map((m) => m.horse)))

// Gom danh sách tất cả các quân ngựa còn trên bàn để vẽ.
const boardHorses = computed(() => {
  const r = room.value
  if (!r?.horses) return []
  const items = []
  for (const color of activeColors.value) {
    const list = r.horses[String(color)] || []
    list.forEach((h, idx) => {
      if (h.coord) {
        items.push({
          key: `${color}-${idx}`,
          color,
          horse: idx,
          row: h.coord[0],
          col: h.coord[1],
          movable: canMove.value && color === you.value && movableSet.value.has(idx),
        })
      }
    })
  }
  return items
})

// Ô đích có thể bấm (gộp nếu trùng tọa độ -> ưu tiên nước đầu).
const targetCells = computed(() => {
  if (!canMove.value) return []
  const seen = new Map()
  for (const mv of legalMoves.value) {
    if (!mv.toCoord) continue
    const key = `${mv.toCoord[0]}-${mv.toCoord[1]}`
    if (!seen.has(key)) {
      seen.set(key, {
        key,
        horse: mv.horse,
        jump: !!mv.jump,
        row: mv.toCoord[0],
        col: mv.toCoord[1],
        kick: mv.kick != null,
      })
    }
  }
  return [...seen.values()]
})

function onHorseClick(item) {
  if (!item.movable) return
  // Đổ 1: một ngựa có thể vừa đi 1 ô vừa nhảy tới cửa chuồng -> để người chơi bấm ô muốn tới.
  if (legalMoves.value.filter((m) => m.horse === item.horse).length > 1) {
    showInfo('Bấm vào ô muốn tới: đi 1 ô, hoặc nhảy tới cửa chuồng gần nhất.')
    return
  }
  moveHorse(item.horse)
}

function onTargetClick(target) {
  moveHorse(target.horse, target.jump)
}

function rankBadge(side) {
  const ranks = room.value?.ranks || []
  const idx = ranks.indexOf(side)
  if (idx === -1) return ''
  return idx === activeColors.value.length - 1 && ranks.length === activeColors.value.length
    ? 'Bét'
    : (RANK_LABELS[idx] || `#${idx + 1}`)
}

const diceExplain = computed(() => {
  const r = room.value
  if (!r || !r.dice) return 'Bấm "Đổ xúc xắc" để bắt đầu.'
  const lastLog = r.log?.[r.log.length - 1]
  if (canMove.value) {
    return `Bạn đổ được ${r.dice} — chọn ngựa hoặc ô đích để đi.`
  }
  return lastLog || `Số vừa đổ: ${r.dice}`
})

const status = computed(() => {
  const r = room.value
  if (!r) return { text: '', tone: 'muted' }
  if (r.fastForwarding) return { text: 'Đang tua nhanh phần còn lại…', tone: 'blue' }
  if (r.winner) {
    const ranks = r.ranks || []
    if (you.value != null) {
      const idx = ranks.indexOf(you.value)
      if (idx === 0) return { text: '🥇 Bạn về nhất!', tone: 'green' }
      if (idx === 1) return { text: '🥈 Bạn về nhì', tone: 'blue' }
      if (idx === 2) return { text: '🥉 Bạn về ba', tone: 'blue' }
      return { text: 'Bạn về bét', tone: 'red' }
    }
    const first = ranks[0]
    return { text: `🏆 ${player(first)?.name ?? COLOR_META[first]?.name} về nhất!`, tone: 'green' }
  }
  if (r.botThinking) {
    return { text: `Bot ${COLOR_META[r.current]?.name || ''} đang chơi…`, tone: 'blue' }
  }
  if (r.waiting) {
    return { text: `Đang chờ người chơi… (${seatedCount.value}/${activeColors.value.length})`, tone: 'muted' }
  }
  if (!r.started) {
    return { text: `Chờ mọi người bấm Sẵn sàng… (${r.ready?.length || 0}/${activeColors.value.length})`, tone: 'muted' }
  }
  if (iAmAbandoned.value) {
    return { text: 'Bạn đã bỏ cuộc — đang xem tiếp', tone: 'muted' }
  }
  if (canRoll.value) return { text: 'Lượt của bạn — Đổ xúc xắc!', tone: 'green' }
  if (canMove.value) return { text: `Chọn ngựa để đi (số ${r.dice})`, tone: 'green' }
  return { text: `Lượt ${COLOR_META[r.current]?.name || ''} · ${player(r.current)?.name ?? ''}`, tone: 'muted' }
})
</script>

<template>
  <section v-if="room" class="game room-view">
    <div class="board-wrap">
      <CompactBar :status="status" :turn-left="turnLeft">
        <button v-if="needReady && you" class="btn small" :class="iAmReady ? '' : 'green'" @click="toggleReady">
          {{ iAmReady ? 'Hủy sẵn sàng' : 'Sẵn sàng' }}
        </button>
        <button v-else-if="canRoll" class="btn green small" @click="rollDice">🎲 Đổ xúc xắc</button>
      </CompactBar>

      <div class="cg-board-shell">
        <div class="cg-board" aria-label="Bàn cờ cá ngựa 15×15">
          <!-- 4 chuồng góc 6×6 -->
          <div class="cg-yard cg-yard-1"></div>
          <div class="cg-yard cg-yard-2"></div>
          <div class="cg-yard cg-yard-3"></div>
          <div class="cg-yard cg-yard-4"></div>

          <!-- 16 vị trí đứng trong 4 chuồng -->
          <template v-for="yard in YARD_SPOTS" :key="`ys-${yard.color}`">
            <div
              v-for="(pt, idx) in yard.cells"
              :key="`ys-${yard.color}-${idx}`"
              class="cg-yard-spot"
              :class="`cg-spot-${yard.color}`"
              :style="{ gridRow: pt[0] + 1, gridColumn: pt[1] + 1 }"
            ></div>
          </template>

          <!-- 52 ô đường đua chính -->
          <div
            v-for="(pt, idx) in TRACK_CELLS"
            :key="`tr-${idx}`"
            class="cg-cell cg-track"
            :class="[
              START_CELL_COLOR[idx] ? `cg-start-${START_CELL_COLOR[idx]}` : '',
              DOOR_CELL_COLOR[idx] ? `cg-door-${DOOR_CELL_COLOR[idx]}` : '',
            ]"
            :style="{ gridRow: pt[0] + 1, gridColumn: pt[1] + 1 }"
          >
            <span v-if="START_CELL_COLOR[idx]" class="cg-cell-mark">★</span>
          </div>

          <!-- 4 làn chuồng đích (bậc 1..6) -->
          <template v-for="lane in HOME_LANES" :key="`hl-${lane.color}`">
            <div
              v-for="(pt, idx) in lane.cells"
              :key="`hl-${lane.color}-${idx}`"
              class="cg-cell cg-home"
              :class="`cg-home-${lane.color}`"
              :style="{ gridRow: pt[0] + 1, gridColumn: pt[1] + 1 }"
            >
              <span class="cg-step-num">{{ idx + 1 }}</span>
            </div>
          </template>

          <!-- Ô ĐÍCH trung tâm 3×3 (4 tam giác màu) -->
          <div class="cg-center">
            <span class="cg-center-label">ĐÍCH</span>
          </div>

          <!-- Vòng đánh dấu ô đích đi được -->
          <button
            v-for="t in targetCells"
            :key="`tg-${t.key}`"
            type="button"
            class="cg-target"
            :class="[`cg-target-c${room.current}`, { 'cg-target-kick': t.kick }]"
            :style="{ gridRow: t.row + 1, gridColumn: t.col + 1 }"
            :title="t.kick ? 'Đá ngựa đối thủ!' : 'Đi tới ô này'"
            @click="onTargetClick(t)"
          ></button>

          <!-- Các quân ngựa trên bàn -->
          <button
            v-for="h in boardHorses"
            :key="h.key"
            type="button"
            class="cg-horse-wrap"
            :class="{ 'cg-horse-movable': h.movable }"
            :disabled="!h.movable"
            :style="{ gridRow: h.row + 1, gridColumn: h.col + 1 }"
            :title="`Ngựa ${COLOR_META[h.color]?.name} #${h.horse + 1}`"
            @click="onHorseClick(h)"
          >
            <span class="cg-horse" :class="`cg-c-${h.color}`"></span>
          </button>
        </div>
      </div>
    </div>

    <!-- Thanh bên -->
    <aside class="card side">
      <div class="status" :class="status.tone">{{ status.text }}</div>

      <!-- Xúc xắc + nút đổ -->
      <div class="cg-dice-box">
        <div class="cg-dice" :class="[`cg-dice-c${diceColor}`, { 'cg-dice-rolling': rolling }]"
             :aria-label="`Xúc xắc ${showDiceFace ? room.dice : ''}`">
          <template v-if="showDiceFace">
            <span
              v-for="slot in 9"
              :key="slot"
              class="cg-pip"
              :class="{ 'cg-pip-on': DICE_PIPS[room.dice]?.includes(slot - 1) }"
            ></span>
          </template>
          <span v-else class="cg-dice-idle">?</span>
        </div>
        <div class="cg-dice-side">
          <p class="small muted cg-dice-desc">{{ diceExplain }}</p>
          <button class="btn green block" :disabled="!canRoll" @click="rollDice">
            🎲 Đổ xúc xắc
          </button>
        </div>
      </div>

      <button
        v-if="needReady && you"
        class="btn block"
        :class="iAmReady ? '' : 'green'"
        @click="toggleReady"
      >
        {{ iAmReady ? 'Hủy sẵn sàng' : '✓ Sẵn sàng' }}
      </button>

      <!-- Danh sách người chơi -->
      <PlayerList
        :sides="activeColors"
        :room="room"
        :you="you"
        :turn-left="turnLeft"
        :playing="playing"
        :need-ready="needReady"
        :get-side-dot="(s) => ({ label: COLOR_META[s]?.short || String(s), class: COLOR_META[s]?.dot || '' })"
      >
        <template #status="{ side }">
          <span v-if="needReady && room.ready?.includes(side)" class="ready small">✓ Sẵn sàng</span>
          <span v-else-if="room.abandoned?.includes(side)" class="cg-abandoned-badge">Bỏ cuộc</span>
          <template v-else-if="player(side)">
            <span class="cg-player-prog small muted">
              {{ room.finished?.[String(side)] ?? 0 }}/4 đích
            </span>
            <span v-if="rankBadge(side)" class="cg-rank-badge">{{ rankBadge(side) }}</span>
          </template>
        </template>
      </PlayerList>
      <p v-if="!you" class="small muted">Bạn đang xem ván này.</p>

      <!-- Diễn biến -->
      <div class="cg-log-box">
        <div class="cg-log-title small muted">Diễn biến</div>
        <ul v-if="room.log?.length" class="cg-log-list small">
          <li v-for="(line, idx) in [...room.log].reverse()" :key="idx">{{ line }}</li>
        </ul>
        <p v-else class="small muted cg-log-empty">Chưa có nước đi nào.</p>
      </div>

      <dl class="meta small">
        <div><dt>Phòng</dt><dd><strong>{{ room.code }}</strong></dd></div>
        <div v-if="isBot"><dt>Độ khó bot</dt><dd>{{ room.levelName || 'Vừa' }}</dd></div>
        <div v-else><dt>Chế độ</dt><dd>Đấu người ({{ activeColors.length }} người)</dd></div>
      </dl>

      <InviteBox v-if="!isBot" :invite-link="inviteLink" :copied="copied" @copy="copyLink" />

      <div class="actions">
        <button v-if="isBot || !playing" class="btn red" :disabled="!you" @click="handleNewGame">Ván mới</button>
        <button class="btn" @click="onLeaveRoom">Rời phòng</button>
      </div>
      <p v-if="!isBot && you" class="small muted">
        Ván đấu người tính elo theo thứ hạng.
        <template v-if="room.turnSeconds === 0">Không giới hạn thời gian.</template>
        <template v-else>Mỗi lượt {{ room.turnSeconds ?? 30 }} giây (hết giờ máy đi giúp; 3 lần liên tiếp bị tính bỏ cuộc).</template>
        Rời phòng giữa ván, hoặc mất kết nối quá 60 giây, bị tính bỏ cuộc.
      </p>
      <CompactButtons />
    </aside>

    <ResultPopup :result="result" @close="closeResult" @new-game="closeResult(); handleNewGame()" />
  </section>
</template>

<style scoped>
/* 4 màu quân cờ cá ngựa */
.cg-board-shell {
  --cg-red: #d64541;
  --cg-red-soft: #f9d7d5;
  --cg-green: #2e9e5b;
  --cg-green-soft: #d5f2e0;
  --cg-yellow: #e0a81c;
  --cg-yellow-soft: #fbf0cd;
  --cg-blue: #3474c4;
  --cg-blue-soft: #d5e6fb;
  width: 100%;
  max-width: 640px;
  margin: 0 auto;
  padding: 8px;
  border-radius: var(--radius);
  background: var(--panel);
  border: 1px solid var(--panel-border);
}

.cg-board {
  display: grid;
  grid-template-columns: repeat(15, minmax(0, 1fr));
  grid-template-rows: repeat(15, minmax(0, 1fr));
  aspect-ratio: 1 / 1;
  width: 100%;
  background: var(--bg);
  border: 2px solid var(--panel-border);
  border-radius: 8px;
  overflow: hidden;
}

.cg-yard {
  border: 1px solid var(--panel-border);
}
.cg-yard-1 { grid-row: 1 / 7; grid-column: 1 / 7; background: var(--cg-red-soft); }
.cg-yard-2 { grid-row: 1 / 7; grid-column: 10 / 16; background: var(--cg-green-soft); }
.cg-yard-3 { grid-row: 10 / 16; grid-column: 10 / 16; background: var(--cg-yellow-soft); }
.cg-yard-4 { grid-row: 10 / 16; grid-column: 1 / 7; background: var(--cg-blue-soft); }

.cg-yard-spot {
  margin: 14%;
  border-radius: 50%;
  background: var(--panel);
  border: 2px solid var(--panel-border);
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.cg-spot-1 { border-color: var(--cg-red); }
.cg-spot-2 { border-color: var(--cg-green); }
.cg-spot-3 { border-color: var(--cg-yellow); }
.cg-spot-4 { border-color: var(--cg-blue); }

.cg-cell {
  border: 1px solid var(--panel-border);
  display: grid;
  place-items: center;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  user-select: none;
}

.cg-track {
  background: var(--panel);
}

.cg-start-1 { background: var(--cg-red); color: #fff; }
.cg-start-2 { background: var(--cg-green); color: #fff; }
.cg-start-3 { background: var(--cg-yellow); color: #2b2a27; }
.cg-start-4 { background: var(--cg-blue); color: #fff; }

.cg-door-1 { box-shadow: inset 0 0 0 2px var(--cg-red); }
.cg-door-2 { box-shadow: inset 0 0 0 2px var(--cg-green); }
.cg-door-3 { box-shadow: inset 0 0 0 2px var(--cg-yellow); }
.cg-door-4 { box-shadow: inset 0 0 0 2px var(--cg-blue); }

.cg-cell-mark {
  font-size: clamp(0.55rem, 1.3vw, 0.85rem);
  line-height: 1;
}

.cg-home-1 { background: var(--cg-red-soft); color: #7f1d1d; }
.cg-home-2 { background: var(--cg-green-soft); color: #14532d; }
.cg-home-3 { background: var(--cg-yellow-soft); color: #713f12; }
.cg-home-4 { background: var(--cg-blue-soft); color: #1e3a8a; }

.cg-step-num {
  font-size: clamp(0.5rem, 1.2vw, 0.78rem);
  font-weight: 700;
  opacity: 0.75;
}

.cg-center {
  grid-row: 7 / 10;
  grid-column: 7 / 10;
  background: conic-gradient(
    from -45deg,
    var(--cg-green) 0deg 90deg,
    var(--cg-yellow) 90deg 180deg,
    var(--cg-blue) 180deg 270deg,
    var(--cg-red) 270deg 360deg
  );
  border: 2px solid var(--panel-border);
  display: grid;
  place-items: center;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.cg-center-label {
  background: rgb(255 255 255 / 0.88);
  color: #2b2a27;
  font-weight: 800;
  font-size: clamp(0.55rem, 1.4vw, 0.85rem);
  padding: 2px 6px;
  border-radius: 6px;
  letter-spacing: 0.04em;
}

.cg-target {
  --cg-team: var(--green);
  z-index: 2;
  margin: 8%;
  border-radius: 50%;
  border: 3px dashed var(--cg-team);
  background: color-mix(in srgb, var(--cg-team) 16%, transparent);
  cursor: pointer;
  padding: 0;
  min-width: 0;
  min-height: 0;
}

/* Vòng ô đích cùng màu đội đang đi. */
.cg-target-c1 { --cg-team: var(--cg-red); }
.cg-target-c2 { --cg-team: var(--cg-green); }
.cg-target-c3 { --cg-team: var(--cg-yellow); }
.cg-target-c4 { --cg-team: var(--cg-blue); }

/* Đá ngựa: vẫn màu đội, nhưng viền liền dày + nền đậm hơn để phân biệt với ô trống. */
.cg-target.cg-target-kick {
  z-index: 4; /* nằm trên ngựa bị đá để bấm chắc chắn trúng vòng (nền trong suốt vẫn thấy ngựa) */
  margin: 2%;
  border: 4px solid var(--cg-team);
  background: color-mix(in srgb, var(--cg-team) 30%, transparent);
}

.cg-horse-wrap {
  z-index: 3;
  border: 0;
  background: transparent;
  padding: 0;
  display: grid;
  place-items: center;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  cursor: default;
}

.cg-horse-wrap.cg-horse-movable {
  cursor: pointer;
}

/* Ngựa không đi được (vd ngựa đối thủ) không chặn chuột: bấm xuyên xuống vòng "đá ngựa" bên dưới. */
.cg-horse-wrap:not(.cg-horse-movable) {
  pointer-events: none;
}

.cg-horse {
  width: 72%;
  height: 72%;
  border-radius: 50%;
  border: 2px solid #fff;
  box-shadow: 0 2px 5px rgb(0 0 0 / 0.35);
  transition: transform 0.12s;
}

.cg-horse-movable .cg-horse {
  box-shadow: 0 0 0 2px var(--accent), 0 2px 6px rgb(0 0 0 / 0.45);
  transform: scale(1.1);
}

.cg-c-1 { background: var(--cg-red); }
.cg-c-2 { background: var(--cg-green); }
.cg-c-3 { background: var(--cg-yellow); }
.cg-c-4 { background: var(--cg-blue); }

/* Xúc xắc & thanh bên */
.cg-dice-box {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px;
  border-radius: 10px;
  background: var(--bg);
  border: 1px solid var(--panel-border);
}

.cg-dice {
  width: 62px;
  height: 62px;
  flex: none;
  border-radius: 12px;
  background: var(--panel);
  border: 2px solid var(--panel-border);
  box-shadow: 0 3px 8px rgb(0 0 0 / 0.14);
  padding: 8px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  grid-template-rows: repeat(3, 1fr);
  place-items: center;
  transition: transform 0.15s;
}

/* Xúc xắc cùng màu với đội đang tới lượt (đang đổ / vừa đổ) để dễ phân biệt.
   Màu lặp lại giá trị của .cg-board-shell vì xúc xắc nằm ở thanh bên, ngoài khung bàn. */
.cg-dice.cg-dice-c1 { background: #d64541; border-color: #a8322f; }
.cg-dice.cg-dice-c2 { background: #2e9e5b; border-color: #1f7442; }
.cg-dice.cg-dice-c3 { background: #e0a81c; border-color: #b08313; }
.cg-dice.cg-dice-c4 { background: #3474c4; border-color: #245797; }
.cg-dice-c1 .cg-pip.cg-pip-on,
.cg-dice-c2 .cg-pip.cg-pip-on,
.cg-dice-c4 .cg-pip.cg-pip-on { background: #fff; }
.cg-dice-c3 .cg-pip.cg-pip-on { background: #2b2a27; } /* nền vàng: chấm tối mới dễ đọc */
.cg-dice-c1 .cg-dice-idle,
.cg-dice-c2 .cg-dice-idle,
.cg-dice-c4 .cg-dice-idle { color: #fff; }
.cg-dice-c3 .cg-dice-idle { color: #2b2a27; }

.cg-dice.cg-dice-rolling {
  transform: rotate(-12deg) scale(1.08);
}

.cg-pip {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: transparent;
}

.cg-pip.cg-pip-on {
  background: var(--text);
}

.cg-dice-idle {
  grid-column: 1 / 4;
  grid-row: 1 / 4;
  font-size: 1.5rem;
  font-weight: 700;
  color: var(--muted);
}

.cg-dice-side {
  flex: 1;
  min-width: 0;
  display: grid;
  gap: 6px;
}

.cg-dice-desc {
  margin: 0;
  line-height: 1.3;
}

.cg-player-prog {
  white-space: nowrap;
}

.cg-rank-badge {
  background: var(--accent);
  color: #2b2a27;
  font-size: 0.72rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 6px;
  white-space: nowrap;
}

.cg-abandoned-badge {
  background: var(--red);
  color: #fff;
  font-size: 0.72rem;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 6px;
  white-space: nowrap;
}

.cg-log-box {
  border: 1px solid var(--panel-border);
  border-radius: 10px;
  padding: 8px 10px;
  background: var(--bg);
}

.cg-log-title {
  font-weight: 700;
  margin-bottom: 4px;
}

.cg-log-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 4px;
  max-height: 150px;
  overflow-y: auto;
}

.cg-log-list li {
  line-height: 1.3;
  color: var(--text);
}

.cg-log-empty {
  margin: 4px 0 0;
}

@media (prefers-color-scheme: dark) {
  .cg-board-shell {
    --cg-red-soft: #4a2323;
    --cg-green-soft: #1d3d2a;
    --cg-yellow-soft: #47391a;
    --cg-blue-soft: #1e324d;
  }
  .cg-home-1 { color: #fecaca; }
  .cg-home-2 { color: #bbf7d0; }
  .cg-home-3 { color: #fef08a; }
  .cg-home-4 { color: #bfdbfe; }
}
</style>
