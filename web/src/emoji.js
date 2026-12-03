// Bảng chọn emoji đầy đủ (thư viện emoji-picker-element, Apache-2.0): chỉ tải khi mở lần đầu.
// Dữ liệu tiếng Việt được Vite đóng gói thành file tĩnh (?url) nên chơi trong LAN không cần Internet
// (mặc định thư viện tải dữ liệu từ CDN).
import EMOJI_DATA_URL from 'emoji-picker-element-data/vi/cldr/data.json?url'

export { EMOJI_DATA_URL }

let loading = null
export function loadEmojiPicker() {
  loading ??= import('emoji-picker-element')
  return loading
}

export const EMOJI_I18N_VI = {
  categoriesLabel: 'Nhóm',
  emojiUnsupportedMessage: 'Trình duyệt không hiển thị được emoji màu.',
  favoritesLabel: 'Dùng gần đây',
  loadingMessage: 'Đang tải…',
  networkErrorMessage: 'Không tải được emoji.',
  regionLabel: 'Bảng chọn emoji',
  searchDescription: 'Khi có kết quả, dùng phím lên/xuống để chọn và Enter để chèn.',
  searchLabel: 'Tìm emoji (vd: cười, tim, lửa)',
  searchResultsLabel: 'Kết quả tìm kiếm',
  skinToneDescription: 'Khi mở, dùng phím lên/xuống để chọn và Enter để xác nhận.',
  skinToneLabel: 'Chọn màu da (đang dùng: {skinTone})',
  skinTonesLabel: 'Màu da',
  skinTones: ['Mặc định', 'Sáng', 'Sáng vừa', 'Vừa', 'Tối vừa', 'Tối'],
  categories: {
    custom: 'Tùy chỉnh',
    'smileys-emotion': 'Mặt cười và cảm xúc',
    'people-body': 'Người và cơ thể',
    'animals-nature': 'Động vật và thiên nhiên',
    'food-drink': 'Đồ ăn và thức uống',
    'travel-places': 'Du lịch và địa điểm',
    activities: 'Hoạt động',
    objects: 'Đồ vật',
    symbols: 'Biểu tượng',
    flags: 'Cờ',
  },
}
