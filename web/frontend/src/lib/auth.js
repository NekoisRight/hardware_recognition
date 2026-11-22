/**
 * 登录状态：token + 用户信息，localStorage 持久化。
 */
import { computed, reactive } from 'vue'
import { api, TOKEN_KEY, USER_KEY } from './api'

function readUser() {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export const authState = reactive({
  token: (() => {
    try {
      return localStorage.getItem(TOKEN_KEY) || ''
    } catch {
      return ''
    }
  })(),
  user: readUser(),
  loading: false,
  checked: false,
})

export const isAuthed = computed(() => Boolean(authState.token))
export const isAdmin = computed(() => authState.user?.role === 'admin')

export function persistSession(token, user) {
  authState.token = token || ''
  authState.user = user || null
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
    if (user) localStorage.setItem(USER_KEY, JSON.stringify(user))
    else localStorage.removeItem(USER_KEY)
  } catch {
    /* localStorage 不可用时退化为内存态 */
  }
}

export function clearSession() {
  persistSession('', null)
}

export async function login(username, password) {
  const data = await api('/auth/login', {
    method: 'POST',
    body: { username, password },
  })
  persistSession(data.token, data.user)
  return data
}

export async function refreshMe() {
  if (!authState.token) return null
  authState.loading = true
  try {
    const data = await api('/auth/me')
    persistSession(authState.token, data.user)
    authState.checked = true
    return data
  } catch (error) {
    if (error.status === 401 || error.status === 403) clearSession()
    throw error
  } finally {
    authState.loading = false
  }
}

export function logout() {
  clearSession()
}

window.addEventListener('optic:unauthorized', () => {
  clearSession()
  if (!window.location.hash.startsWith('#/login')) {
    window.location.hash = '#/login'
  }
})
