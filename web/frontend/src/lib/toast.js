/**
 * 终端风格消息提示。
 */
import { reactive } from 'vue'

let seq = 0
export const toasts = reactive([])

export function pushToast(message, type = 'info', ttl = 3600) {
  const id = ++seq
  toasts.push({ id, message: String(message || ''), type })
  window.setTimeout(() => dismiss(id), ttl)
  return id
}

export function dismiss(id) {
  const index = toasts.findIndex((item) => item.id === id)
  if (index >= 0) toasts.splice(index, 1)
}

export const toastOk = (message) => pushToast(message, 'ok')
export const toastError = (message) => pushToast(message, 'error', 4600)
