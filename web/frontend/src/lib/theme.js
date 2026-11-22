/**
 * 双主题：亮色羊皮纸（默认）/ 暗色暗房。
 */
import { ref } from 'vue'

const THEME_KEY = 'optic_theme'

function initialTheme() {
  try {
    const stored = localStorage.getItem(THEME_KEY)
    if (stored === 'light' || stored === 'dark') return stored
  } catch {
    /* ignore */
  }
  return 'light'
}

export const theme = ref(initialTheme())

export function applyTheme(value) {
  const next = value === 'dark' ? 'dark' : 'light'
  theme.value = next
  document.documentElement.dataset.theme = next
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.setAttribute('content', next === 'dark' ? '#111215' : '#F4F1EA')
  try {
    localStorage.setItem(THEME_KEY, next)
  } catch {
    /* ignore */
  }
}

export function toggleTheme() {
  applyTheme(theme.value === 'dark' ? 'light' : 'dark')
}

applyTheme(theme.value)
