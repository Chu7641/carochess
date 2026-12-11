<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'

const props = defineProps({
  value: { type: Number, default: null },
  color: { type: Number, default: 1 },
  rollSeq: { type: Number, default: 0 },
  // Số vừa đổ chưa dùng: xúc xắc nằm lại trên bàn; đi ngựa xong (false) thì mờ dần và biến mất.
  keep: { type: Boolean, default: false },
})

// settled: xúc xắc đã dừng (hoặc không lăn 3D được) -> màn chơi mới chuyển lượt.
// mode: true nếu lượt này lăn 3D được, false nếu phải dùng xúc xắc 2D dự phòng.
const emit = defineEmits(['settled', 'mode'])

const TEAM_COLORSETS = {
  1: { name: 'cangua-1', foreground: '#ffffff', background: '#d64541', outline: '#9b2c29', texture: 'none', material: 'plastic' },
  2: { name: 'cangua-2', foreground: '#ffffff', background: '#2e9e5b', outline: '#1c6b3b', texture: 'none', material: 'plastic' },
  3: { name: 'cangua-3', foreground: '#2b2a27', background: '#e0a81c', outline: '#a3760e', texture: 'none', material: 'plastic' },
  4: { name: 'cangua-4', foreground: '#ffffff', background: '#3474c4', outline: '#214e87', texture: 'none', material: 'plastic' },
}

// Hướng ném: xúc xắc bay ra từ góc chuồng của đội đang đổ, lao về phía giữa bàn.
// Thư viện đặt xúc xắc ở phía NGƯỢC dấu của vector ném; trục y của cảnh hướng lên trên màn hình.
const THROW_SIGN = {
  1: { x: 1, y: -1 }, // Đỏ: góc trên trái
  2: { x: -1, y: -1 }, // Xanh lá: góc trên phải
  3: { x: -1, y: 1 }, // Vàng: góc dưới phải
  4: { x: 1, y: 1 }, // Xanh dương: góc dưới trái
}
const SPIN = 3.2 // nhân tốc độ xoay mặc định của thư viện (lăn nhiều vòng hơn)
const FADE_MS = 260
const MIN_BOARD_PX = 160

let instanceCounter = 0
const containerId = `cg-dice-3d-${++instanceCounter}-${Math.random().toString(36).slice(2, 6)}`

const containerRef = ref(null)
const visible = ref(false)
const fading = ref(false)

let box = null
let initPromise = null
let disabled = false
let lastColor = null
let throwColor = 1
let activeRollId = 0
let clearTimer = null
let stillRaf = 0
let resizeObserver = null

function stopWatchers() {
  clearTimeout(clearTimer)
  clearTimer = null
  cancelAnimationFrame(stillRaf)
  stillRaf = 0
}

function prefersReducedMotion() {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

function hasWebGL() {
  try {
    const c = document.createElement('canvas')
    const gl = c.getContext('webgl2') || c.getContext('webgl') || c.getContext('experimental-webgl')
    if (!gl) return false
    gl.getExtension?.('WEBGL_lose_context')?.loseContext()
    return true
  } catch {
    return false
  }
}

function syncDimensions() {
  if (!box || !containerRef.value) return
  const w = containerRef.value.clientWidth
  const h = containerRef.value.clientHeight
  if (w > 0 && h > 0) {
    try {
      box.setDimensions({ x: w, y: h })
      box.renderer.render(box.scene, box.camera) // vẽ lại xúc xắc đang nằm trên bàn
    } catch { /* bỏ qua lỗi resize tạm thời */ }
  }
}

// Thay cú ném ngẫu nhiên của thư viện: ném từ góc chuồng đội đang đổ vào giữa bàn, xoay mạnh hơn.
function aimedThrow(notation) {
  const b = this
  if (b.rolling) {
    b.clearDice()
    b.rolling = false
  }
  const sign = THROW_SIGN[throwColor] || THROW_SIGN[1]
  const jitter = () => 0.8 + Math.random() * 0.4
  const t = {
    x: sign.x * b.display.currentWidth * 0.6 * jitter(),
    y: sign.y * b.display.currentHeight * 0.6 * jitter(),
  }
  const n = Math.hypot(t.x, t.y) + 100
  const force = (Math.random() + 3) * n * b.strength
  const vectors = b.getNotationVectors(notation, t, force, n)
  for (const v of vectors?.vectors || []) {
    // Thư viện thả xúc xắc sát mép bàn (90%) trên cao nên lúc rơi bị lòi ra ngoài khung và bị cắt.
    // Thả từ khoảng giữa chuồng của đội (~55%) và thấp hơn một chút để luôn nằm trong khung.
    if (v.pos) {
      v.pos.x *= 0.6
      v.pos.y *= 0.6
      v.pos.z = Math.min(v.pos.z, 260)
    }
    if (!v.angle) continue
    v.angle.x *= SPIN
    v.angle.y *= SPIN
    v.angle.z = (Math.random() * 2 - 1) * 12
  }
  return vectors
}

async function ensureBox(initialColor) {
  if (disabled) return null
  if (box) return box
  if (initPromise) return initPromise
  if (prefersReducedMotion() || !hasWebGL() || !containerRef.value) {
    disabled = true
    return null
  }

  initPromise = (async () => {
    try {
      const mod = await import('@3d-dice/dice-box-threejs')
      const DiceBox = mod.default || mod
      if (!containerRef.value) return null

      const colorset = TEAM_COLORSETS[initialColor] || TEAM_COLORSETS[1]
      const instance = new DiceBox(`#${containerId}`, {
        sounds: false,
        shadows: true,
        theme_customColorset: colorset,
        theme_texture: 'none',
        theme_material: 'plastic',
        gravity_multiplier: 800, // rơi nhanh, dứt khoát hơn
        strength: 1.3,
        baseScale: 95,
        light_intensity: 0.9,
      })
      // Gỡ listener resize ẩn danh của thư viện để tự quản lý và dọn sạch khi rời phòng.
      instance.resizeWorld = () => {}
      instance.startClickThrow = aimedThrow
      await instance.initialize()
      if (!containerRef.value) {
        disposeBox(instance)
        return null
      }
      box = instance
      lastColor = initialColor
      syncDimensions()
      return box
    } catch {
      disabled = true
      return null
    } finally {
      initPromise = null
    }
  })()

  return initPromise
}

function disposeBox(instance) {
  if (!instance) return
  try {
    instance.clearDice?.()
    instance.scene?.traverse?.((obj) => {
      obj.geometry?.dispose?.()
      const mats = Array.isArray(obj.material) ? obj.material : obj.material ? [obj.material] : []
      for (const m of mats) {
        m.map?.dispose?.()
        m.bumpMap?.dispose?.()
        m.dispose?.()
      }
    })
    instance.renderer?.dispose?.()
    instance.renderer?.forceContextLoss?.()
    instance.renderer?.domElement?.remove?.()
  } catch { /* bỏ qua khi đóng cảnh */ }
}

function settle(rollId) {
  if (rollId !== activeRollId) return
  cancelAnimationFrame(stillRaf)
  stillRaf = 0
  emit('settled')
}

// Thư viện chỉ báo xong khi xúc xắc "ngủ" (đứng yên thêm ~1 giây). Tự dò lúc xúc xắc đã đứng yên
// bằng mắt thường để báo sớm, khỏi phải chờ.
function watchStill(instance, rollId) {
  const startedAt = performance.now()
  let calmFrames = 0
  const tick = () => {
    if (rollId !== activeRollId) return
    const body = instance.diceList?.[0]?.body
    if (body && performance.now() - startedAt > 350) {
      const calm = body.velocity.length() < 12 && body.angularVelocity.length() < 0.5
      calmFrames = calm ? calmFrames + 1 : 0
      if (calmFrames >= 5) return settle(rollId)
    }
    stillRaf = requestAnimationFrame(tick)
  }
  stillRaf = requestAnimationFrame(tick)
}

function fadeOut() {
  clearTimeout(clearTimer)
  if (!visible.value) return
  fading.value = true
  const rollId = activeRollId
  clearTimer = setTimeout(() => {
    if (rollId !== activeRollId) return
    try {
      box?.clearDice()
      if (box) box.running = false
    } catch { /* bỏ qua */ }
    visible.value = false
    fading.value = false
  }, FADE_MS)
}

async function runRoll(num, color) {
  const rollId = ++activeRollId
  stopWatchers()
  const el = containerRef.value
  const usable = !prefersReducedMotion() && !disabled && el &&
    el.clientWidth >= MIN_BOARD_PX && el.clientHeight >= MIN_BOARD_PX
  if (!usable) {
    emit('mode', false)
    return settle(rollId)
  }

  fading.value = false
  visible.value = true

  const instance = await ensureBox(color)
  if (rollId !== activeRollId) return
  if (!instance) {
    visible.value = false
    emit('mode', false)
    return settle(rollId)
  }
  emit('mode', true)

  try {
    syncDimensions()
    if (color !== lastColor) {
      const cs = TEAM_COLORSETS[color] || TEAM_COLORSETS[1]
      await instance.updateConfig({ theme_customColorset: cs })
      if (rollId !== activeRollId) return
      lastColor = color
    }
    throwColor = color
    instance.clearDice()
    // Cú pháp ép kết quả xác định của @3d-dice/dice-box-threejs: 1dpip@<1..6>
    const done = instance.roll(`1dpip@${num}`)
    watchStill(instance, rollId)
    await done
    if (rollId !== activeRollId) return
    settle(rollId)
    // Xúc xắc nằm yên trên bàn: dừng vòng vẽ liên tục của thư viện (khung hình cuối vẫn hiện).
    instance.running = false
    if (!props.keep) fadeOut()
  } catch {
    visible.value = false
    fading.value = false
    emit('mode', false)
    settle(rollId)
  }
}

watch(() => props.rollSeq, (seq) => {
  if (seq > 0 && props.value >= 1 && props.value <= 6) {
    runRoll(props.value, props.color || 1)
  }
})

// Đi ngựa xong (số đã dùng): xúc xắc mờ dần rồi biến mất, nhường chỗ cho lượt sau.
watch(() => props.keep, (keep) => {
  if (!keep) fadeOut()
})

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined' && containerRef.value) {
    resizeObserver = new ResizeObserver(syncDimensions)
    resizeObserver.observe(containerRef.value)
  }
  window.addEventListener('resize', syncDimensions)
})

onUnmounted(() => {
  activeRollId += 1
  stopWatchers()
  resizeObserver?.disconnect()
  resizeObserver = null
  window.removeEventListener('resize', syncDimensions)
  disposeBox(box)
  box = null
})
</script>

<template>
  <div
    :id="containerId"
    ref="containerRef"
    class="cg-dice-overlay"
    :class="{ 'cg-overlay-visible': visible, 'cg-overlay-fading': fading }"
    aria-hidden="true"
  ></div>
</template>

<style scoped>
.cg-dice-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  pointer-events: none;
  overflow: hidden;
  border-radius: var(--radius);
  opacity: 0;
  transition: opacity 260ms ease-out;
}

.cg-dice-overlay.cg-overlay-visible {
  opacity: 1;
}

.cg-dice-overlay.cg-overlay-fading {
  opacity: 0;
}

.cg-dice-overlay :deep(canvas) {
  display: block;
  width: 100% !important;
  height: 100% !important;
  pointer-events: none;
}
</style>
