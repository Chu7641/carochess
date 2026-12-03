<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { chatView, sendChat, state } from '../game.js'
import { EMOJI_DATA_URL, EMOJI_I18N_VI, loadEmojiPicker } from '../emoji.js'

const GRAPHEME_SEG = typeof Intl !== 'undefined' && Intl.Segmenter
  ? new Intl.Segmenter('en', { granularity: 'grapheme' })
  : null

function loadOpenPref() {
  try {
    return localStorage.getItem('caro.chat_open') === '1'
  } catch {
    return false
  }
}

function saveOpenPref(val) {
  try {
    localStorage.setItem('caro.chat_open', val ? '1' : '0')
  } catch { /* ẩn danh */ }
}

const isOpen = ref(loadOpenPref())
const activeTab = ref(state.code ? 'room' : 'lobby')
const draft = ref('')
const showEmoji = ref(false)
const pickerReady = ref(false) // thư viện bảng emoji đã tải xong (chỉ tải khi mở lần đầu)
const stickToBottom = ref(true)

const listRef = ref(null)
const inputRef = ref(null)
const emojiAreaRef = ref(null)

const activeChannel = computed(() => (state.code ? activeTab.value : 'lobby'))
const messages = computed(() => (activeChannel.value === 'room' ? state.chat.room : state.chat.lobby))
const totalUnread = computed(() => state.chat.unread.lobby + (state.code ? state.chat.unread.room : 0))

function syncView() {
  chatView.open = isOpen.value
  chatView.channel = activeChannel.value
  if (isOpen.value) {
    state.chat.unread[activeChannel.value] = 0
  }
}

function scrollToBottom() {
  const el = listRef.value
  if (el) el.scrollTop = el.scrollHeight
}

function onScroll() {
  const el = listRef.value
  if (!el) return
  stickToBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 40
}

function toggleOpen() {
  isOpen.value = !isOpen.value
  saveOpenPref(isOpen.value)
  if (!isOpen.value) showEmoji.value = false
  syncView()
  if (isOpen.value) {
    stickToBottom.value = true
    nextTick(scrollToBottom)
  }
}

function selectTab(tab) {
  activeTab.value = tab
  syncView()
  stickToBottom.value = true
  nextTick(scrollToBottom)
}

function submit() {
  const text = draft.value.trim()
  if (!text || !state.connected) return
  sendChat(activeChannel.value, draft.value)
  draft.value = ''
  showEmoji.value = false
  stickToBottom.value = true
  nextTick(() => {
    scrollToBottom()
    inputRef.value?.focus()
  })
}

async function toggleEmoji() {
  if (!pickerReady.value) {
    try {
      await loadEmojiPicker()
      pickerReady.value = true
    } catch {
      return
    }
  }
  showEmoji.value = !showEmoji.value
}

function insertEmoji(emoji) {
  if (draft.value.length + emoji.length > 300) return
  const el = inputRef.value
  const start = el?.selectionStart ?? draft.value.length
  const end = el?.selectionEnd ?? draft.value.length
  draft.value = draft.value.slice(0, start) + emoji + draft.value.slice(end)
  const pos = start + emoji.length
  nextTick(() => {
    if (el) {
      el.focus()
      el.setSelectionRange(pos, pos)
    }
  })
}

function formatTime(at) {
  if (!at) return ''
  const d = new Date(at * 1000)
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `${hh}:${mm}`
}

function isEmojiOnly(text) {
  const trimmed = (text || '').trim()
  if (!trimmed || !GRAPHEME_SEG) return false
  const parts = [...GRAPHEME_SEG.segment(trimmed)]
    .map((s) => s.segment)
    .filter((s) => s.trim())
  return parts.length >= 1 && parts.length <= 3 && parts.every((p) => /\p{Extended_Pictographic}/u.test(p))
}

function onDocClick(e) {
  if (showEmoji.value && emojiAreaRef.value && !emojiAreaRef.value.contains(e.target)) {
    showEmoji.value = false
  }
}

function onKeydown(e) {
  if (e.key === 'Escape' && showEmoji.value) {
    showEmoji.value = false
  }
}

watch(() => state.code, (code, prev) => {
  if (code && !prev) {
    activeTab.value = 'room'
  } else if (!code) {
    activeTab.value = 'lobby'
  }
  syncView()
  if (isOpen.value) {
    stickToBottom.value = true
    nextTick(scrollToBottom)
  }
})

watch(() => messages.value.length, () => {
  if (isOpen.value && stickToBottom.value) {
    nextTick(scrollToBottom)
  }
})

onMounted(() => {
  syncView()
  if (isOpen.value) nextTick(scrollToBottom)
  document.addEventListener('click', onDocClick)
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  chatView.open = false
  document.removeEventListener('click', onDocClick)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div class="chat-widget">
    <!-- Khung chat nổi -->
    <section v-if="isOpen" class="card chat-panel" aria-label="Khung trò chuyện">
      <header class="chat-header">
        <div v-if="state.code" class="segmented chat-tabs">
          <button
            type="button"
            :class="{ active: activeChannel === 'room' }"
            @click="selectTab('room')"
          >
            Phòng
            <span v-if="state.chat.unread.room && activeChannel !== 'room'" class="chat-tab-badge">
              {{ state.chat.unread.room }}
            </span>
          </button>
          <button
            type="button"
            :class="{ active: activeChannel === 'lobby' }"
            @click="selectTab('lobby')"
          >
            Sảnh
            <span v-if="state.chat.unread.lobby && activeChannel !== 'lobby'" class="chat-tab-badge">
              {{ state.chat.unread.lobby }}
            </span>
          </button>
        </div>
        <strong v-else class="chat-title">Trò chuyện sảnh</strong>
        <button
          type="button"
          class="chat-close"
          title="Thu gọn"
          aria-label="Thu gọn"
          @click="toggleOpen"
        >
          ✕
        </button>
      </header>

      <!-- Danh sách tin nhắn -->
      <div ref="listRef" class="chat-messages" @scroll="onScroll">
        <p v-if="!messages.length" class="chat-empty small muted">
          Chưa có tin nhắn nào.
        </p>
        <div
          v-for="m in messages"
          :key="m.id"
          class="chat-msg"
          :class="{ 'chat-msg-me': m.name === state.user?.username }"
        >
          <div class="chat-msg-meta">
            <strong class="chat-msg-name">{{ m.name }}</strong>
            <span v-if="m.admin" class="chat-admin-badge">Admin</span>
            <span class="chat-msg-time muted">{{ formatTime(m.at) }}</span>
          </div>
          <div class="chat-msg-text" :class="{ 'chat-text-emoji': isEmojiOnly(m.text) }">
            {{ m.text }}
          </div>
        </div>
      </div>

      <!-- Thanh nhập liệu + bảng chọn emoji -->
      <div ref="emojiAreaRef" class="chat-input-wrap">
        <!-- v-show: giữ bảng (tab đang xem, ô tìm kiếm) giữa các lần mở -->
        <div v-if="pickerReady" v-show="showEmoji" class="chat-emoji-popover card">
          <emoji-picker
            class="chat-picker"
            locale="vi"
            :data-source="EMOJI_DATA_URL"
            :i18n.prop="EMOJI_I18N_VI"
            @emoji-click="insertEmoji($event.detail.unicode)"
          />
        </div>
        <form class="chat-form" @submit.prevent="submit">
          <button
            type="button"
            class="chat-emoji-toggle"
            :class="{ 'chat-emoji-active': showEmoji }"
            title="Chèn emoji"
            aria-label="Chèn emoji"
            @click="toggleEmoji"
          >
            😊
          </button>
          <input
            ref="inputRef"
            v-model="draft"
            class="input chat-input"
            maxlength="300"
            placeholder="Nhập tin nhắn…"
            aria-label="Nội dung tin nhắn"
          />
          <button
            type="submit"
            class="btn green chat-send-btn"
            :disabled="!state.connected || !draft.trim()"
          >
            Gửi
          </button>
        </form>
      </div>
    </section>

    <!-- Nút tròn nổi mở/đóng chat -->
    <button
      type="button"
      class="chat-fab"
      :title="isOpen ? 'Thu gọn chat' : 'Mở chat'"
      aria-label="Mở chat"
      @click="toggleOpen"
    >
      <span class="chat-fab-icon">💬</span>
      <span v-if="totalUnread > 0" class="chat-fab-badge">
        {{ totalUnread > 99 ? '99+' : totalUnread }}
      </span>
    </button>
  </div>
</template>

<style scoped>
.chat-widget {
  position: fixed;
  right: 16px;
  bottom: 16px;
  z-index: 40;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 10px;
}

.chat-fab {
  position: relative;
  width: 52px;
  height: 52px;
  border-radius: 50%;
  border: 1px solid var(--panel-border);
  background: var(--green);
  color: #fff;
  cursor: pointer;
  display: grid;
  place-items: center;
  box-shadow: 0 4px 14px rgb(0 0 0 / 0.25);
  transition: transform 0.12s, filter 0.15s;
}

.chat-fab:hover {
  transform: translateY(-1px);
  filter: brightness(1.08);
}

.chat-fab-icon {
  font-size: 1.4rem;
  line-height: 1;
}

.chat-fab-badge {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  border-radius: 10px;
  background: var(--red);
  color: #fff;
  font-size: 0.72rem;
  font-weight: 700;
  display: grid;
  place-items: center;
}

.chat-panel {
  width: 340px;
  height: 460px;
  max-height: calc(100vh - 96px);
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: 0 10px 28px rgb(0 0 0 / 0.25);
}

.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--panel-border);
  background: var(--bg);
}

.chat-tabs {
  flex: 1;
  font-size: 0.85rem;
}

.chat-tabs button {
  padding: 5px 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
}

.chat-tab-badge {
  background: var(--red);
  color: #fff;
  border-radius: 999px;
  padding: 0 5px;
  font-size: 0.7rem;
  font-weight: 700;
  line-height: 1.4;
}

.chat-title {
  font-size: 0.95rem;
}

.chat-close {
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 1.1rem;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  cursor: pointer;
  flex: none;
}

.chat-close:hover {
  background: var(--panel-border);
  color: var(--text);
}

.chat-messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.chat-empty {
  margin: auto 0;
  text-align: center;
}

.chat-msg {
  padding: 6px 9px;
  border-radius: 8px;
  background: var(--bg);
  border: 1px solid var(--panel-border);
  align-self: flex-start;
  max-width: 90%;
  word-break: break-word;
}

.chat-msg.chat-msg-me {
  align-self: flex-end;
  border-color: var(--blue);
  background: rgb(67 99 145 / 0.12);
}

.chat-msg-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  margin-bottom: 2px;
}

.chat-msg-name {
  color: var(--text);
}

.chat-admin-badge {
  background: var(--accent);
  color: #2b2a27;
  border-radius: 4px;
  padding: 0 4px;
  font-size: 0.65rem;
  font-weight: 700;
}

.chat-msg-time {
  margin-left: auto;
  font-size: 0.7rem;
}

.chat-msg-text {
  font-size: 0.9rem;
  line-height: 1.35;
}

.chat-text-emoji {
  font-size: 1.8rem;
  line-height: 1.2;
}

.chat-input-wrap {
  position: relative;
  padding: 8px 10px;
  border-top: 1px solid var(--panel-border);
  background: var(--bg);
}

.chat-form {
  display: flex;
  align-items: center;
  gap: 6px;
}

.chat-emoji-toggle {
  flex: none;
  width: 34px;
  height: 34px;
  border-radius: 8px;
  border: 1px solid var(--panel-border);
  background: var(--panel);
  cursor: pointer;
  font-size: 1.1rem;
  display: grid;
  place-items: center;
}

.chat-emoji-toggle.chat-emoji-active,
.chat-emoji-toggle:hover {
  border-color: var(--accent);
}

.chat-input {
  flex: 1;
  min-width: 0;
  padding: 6px 8px;
}

.chat-send-btn {
  flex: none;
  padding: 6px 12px;
}

.chat-emoji-popover {
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: calc(100% + 6px);
  padding: 0;
  overflow: hidden;
  box-shadow: 0 6px 18px rgb(0 0 0 / 0.22);
}

.chat-picker {
  width: 100%;
  height: 290px;
  --num-columns: 8;
  --emoji-size: 1.25rem;
  --emoji-padding: 0.35rem;
  --border-size: 0;
}

@media (max-width: 560px) {
  .chat-widget {
    right: 10px;
    bottom: 10px;
  }
  .chat-panel {
    width: calc(100vw - 20px);
    height: calc(100vh - 84px);
    max-height: calc(100vh - 84px);
  }
}
</style>
