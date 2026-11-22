/**
 * 显示格式化工具。
 */

export const CLASS_META = {
  CPU: { label: '中央处理器', en: 'CENTRAL PROCESSING UNIT', accent: '#C2410C' },
  GPU: { label: '图形处理器 / 显卡', en: 'GRAPHICS PROCESSING UNIT', accent: '#B91C1C' },
  内存条: { label: '内存条 / DRAM', en: 'MEMORY MODULE', accent: '#15803D' },
  水冷: { label: '一体式水冷散热', en: 'LIQUID COOLING AIO', accent: '#0F766E' },
  风冷: { label: '风冷散热器', en: 'AIR COOLER', accent: '#57534E' },
}

export const MODE_META = [
  { value: 'detect', cn: '目标检测', en: 'OBJECT DETECTION' },
  { value: 'ocr', cn: '文字 OCR', en: 'TEXT OCR' },
  { value: 'segment', cn: '轮廓分割', en: 'CONTOUR SEGMENT' },
  { value: 'compare', cn: '模型对比', en: 'MODEL COMPARISON' },
]

export function classLabel(name) {
  return CLASS_META[name]?.label || name || '—'
}

export function classEn(name) {
  return CLASS_META[name]?.en || ''
}

export function classAccent(name) {
  return CLASS_META[name]?.accent || '#18181B'
}

export function pct(value, digits = 1) {
  const num = Number(value)
  if (!Number.isFinite(num)) return '—'
  const ratio = num <= 1 ? num * 100 : num
  return `${ratio.toFixed(digits)}%`
}

export function confClass(value, threshold = 0.75) {
  return Number(value) >= Number(threshold) ? 'PASS' : 'REVIEW'
}

export function bboxText(bbox) {
  if (!Array.isArray(bbox) || bbox.length !== 4) return '—'
  return `[${bbox.map((n) => String(Math.round(n)).padStart(4, '0')).join(', ')}]`
}

export function fmtDateTime(iso) {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const pad = (n) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

export function fmtDateShort(iso) {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}/${pad(date.getDate())}`
}

export function fmtDuration(ms) {
  const total = Math.max(0, Math.round(Number(ms) || 0))
  if (total < 1000) return `${total} ms`
  const seconds = total / 1000
  if (seconds < 60) return `${seconds.toFixed(1)} s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}m ${String(s).padStart(2, '0')}s`
}

export function fmtClock(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

export function fmtBytes(size) {
  const num = Number(size) || 0
  if (num < 1024) return `${num} B`
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`
  return `${(num / (1024 * 1024)).toFixed(2)} MB`
}

export function truncate(text, length = 120) {
  const str = String(text || '')
  return str.length > length ? `${str.slice(0, length)}…` : str
}

export function levelTone(code) {
  return (
    {
      S: 'accent',
      A: 'green',
      B: 'ink',
      C: 'muted',
      D: 'danger',
    }[code] || 'ink'
  )
}
