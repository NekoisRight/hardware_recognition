/**
 * API 客户端：统一 base URL、鉴权头、错误信息与 401 事件。
 */

const DEFAULT_BASE = 'http://127.0.0.1:8000/api'

export const API_BASE = (import.meta.env.VITE_API_BASE || DEFAULT_BASE).replace(/\/+$/, '')

export const API_ORIGIN = (() => {
  try {
    return new URL(API_BASE, window.location.href).origin
  } catch {
    return 'http://127.0.0.1:8000'
  }
})()

export const TOKEN_KEY = 'optic_token'
export const USER_KEY = 'optic_user'

export function mediaUrl(path) {
  if (!path) return ''
  if (/^https?:\/\//i.test(path) || path.startsWith('data:') || path.startsWith('blob:')) {
    return path
  }
  return API_ORIGIN + (path.startsWith('/') ? path : `/${path}`)
}

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || ''
  } catch {
    return ''
  }
}

export class ApiError extends Error {
  constructor(message, status = 0, detail = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

function normaliseDetail(payload, fallback) {
  if (!payload) return fallback
  const detail = payload.detail ?? payload.message
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((row) => {
        const loc = Array.isArray(row.loc) ? row.loc.filter((p) => p !== 'body').join('.') : ''
        return `${loc ? loc + ': ' : ''}${row.msg || '参数不合法'}`
      })
      .join('；')
  }
  return fallback
}

function buildUrl(path, params) {
  const url = path.startsWith('http') ? path : `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`
  if (!params) return url
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') search.append(key, value)
  })
  const qs = search.toString()
  return qs ? `${url}${url.includes('?') ? '&' : '?'}${qs}` : url
}

export async function api(path, options = {}) {
  const { method = 'GET', body, params, headers = {}, signal } = options
  const finalHeaders = { Accept: 'application/json', ...headers }
  const token = getToken()
  if (token) finalHeaders.Authorization = `Bearer ${token}`

  let payload = body
  if (body !== undefined && body !== null && !(body instanceof FormData)) {
    finalHeaders['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }

  let response
  try {
    response = await fetch(buildUrl(path, params), {
      method,
      headers: finalHeaders,
      body: payload,
      signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new ApiError('无法连接后端服务（http://127.0.0.1:8000），请确认 FastAPI 已启动。')
  }

  if (response.status === 401 && token) {
    window.dispatchEvent(new CustomEvent('optic:unauthorized'))
  }

  const contentType = response.headers.get('content-type') || ''
  const isJson = contentType.includes('application/json')
  const data = isJson ? await response.json().catch(() => null) : await response.text()

  if (!response.ok) {
    throw new ApiError(
      normaliseDetail(data, `请求失败（HTTP ${response.status}）`),
      response.status,
      data,
    )
  }
  return data
}

export async function fetchBlob(path, { signal } = {}) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const url = path.startsWith('http') ? path : mediaUrl(path)
  const response = await fetch(url, { headers, signal })
  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new ApiError(`读取图像失败（HTTP ${response.status}）${text ? '：' + text.slice(0, 120) : ''}`)
  }
  return response.blob()
}

export async function apiBlob(path, params) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try {
    response = await fetch(buildUrl(path, params), { headers, cache: 'no-store' })
  } catch {
    throw new ApiError('无法连接后端服务，请确认 FastAPI 已启动。')
  }
  if (!response.ok) {
    let payload = null
    try {
      payload = await response.json()
    } catch {
      /* 非 JSON 错误 */
    }
    throw new ApiError(normaliseDetail(payload, `读取图像失败（HTTP ${response.status}）`), response.status, payload)
  }
  return response.blob()
}

export async function postFrame(blob, mode = 'detect', modelKey = '') {
  const token = getToken()
  const headers = { 'Content-Type': blob.type || 'image/jpeg' }
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try {
    response = await fetch(buildUrl('/predict/frame', { mode, model_key: modelKey }), {
      method: 'POST',
      headers,
      body: blob,
    })
  } catch {
    throw new ApiError('无法连接后端服务，请确认 FastAPI 已启动。')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(normaliseDetail(data, `识别失败（HTTP ${response.status}）`), response.status, data)
  }
  return data
}
