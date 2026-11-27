// Cửa sổ nhỏ cho màn chơi: Document Picture-in-Picture (Chrome/Edge, luôn nổi trên cùng),
// không hỗ trợ thì mở popup ?compact=1.
import { createApp } from 'vue'
import { showError, state } from './game.js'
import MiniRoom from './components/MiniRoom.vue'

let pip = null

export async function openMiniWindow() {
  const code = state.code
  if (!code) return
  if (pip && !pip.closed) {
    pip.focus()
    return
  }
  if (!('documentPictureInPicture' in window)) {
    window.open(`${location.pathname}?room=${encodeURIComponent(code)}&compact=1`, 'mini', 'width=380,height=480')
    return
  }
  try {
    pip = await window.documentPictureInPicture.requestWindow({ width: 380, height: 460 })
  } catch {
    showError('Trình duyệt không cho mở cửa sổ nhỏ.')
    return
  }
  const doc = pip.document
  // Cửa sổ PiP là about:blank: chép stylesheet sang, link phải dùng đường dẫn tuyệt đối.
  for (const node of document.querySelectorAll('link[rel="stylesheet"], style')) {
    if (node.tagName === 'LINK') {
      const link = doc.createElement('link')
      link.rel = 'stylesheet'
      link.href = node.href
      doc.head.appendChild(link)
    } else {
      doc.head.appendChild(node.cloneNode(true))
    }
  }
  doc.title = document.title
  doc.documentElement.lang = document.documentElement.lang
  doc.body.classList.add('compact-mode')
  const host = doc.createElement('div')
  doc.body.appendChild(host)
  // Dùng chung state với trang chính (cùng JS), không mở thêm kết nối WebSocket.
  const app = createApp(MiniRoom)
  app.mount(host)
  pip.addEventListener('pagehide', () => {
    app.unmount()
    pip = null
  })
}
