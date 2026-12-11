import axios from 'axios'
import { ElMessage } from 'element-plus'

export const TOKEN_KEY = 'lol_token'
export const USER_KEY = 'lol_user'
export const EXPIRES_AT_KEY = 'lol_token_exp'
export const TTL_MS_KEY = 'lol_token_ttl'
export const REMEMBER_KEY = 'lol_token_remember'

const ALL_SESSION_KEYS = [TOKEN_KEY, USER_KEY, EXPIRES_AT_KEY, TTL_MS_KEY, REMEMBER_KEY]

function parseJwtPayload(token: string): Record<string, unknown> | null {
  try {
    const parts = token.split('.')
    if (parts.length < 2) return null
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=')
    return JSON.parse(atob(padded)) as Record<string, unknown>
  } catch {
    return null
  }
}

function clearStorage(storage: Storage): void {
  for (const key of ALL_SESSION_KEYS) {
    storage.removeItem(key)
  }
}

function activeStorage(): Storage {
  if (sessionStorage.getItem(TOKEN_KEY)) return sessionStorage
  return localStorage
}

export function readToken(): string {
  return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || ''
}

export function isRememberedSession(): boolean {
  if (sessionStorage.getItem(TOKEN_KEY)) return false
  const token = localStorage.getItem(TOKEN_KEY)
  if (!token) return false
  if (localStorage.getItem(REMEMBER_KEY) === '1') return true
  return parseJwtPayload(token)?.rmb === true
}

export function readTokenTiming(): { expiresAt: number; ttlMs: number } {
  const storage = activeStorage()
  const token = storage.getItem(TOKEN_KEY) || ''
  let expiresAt = Number(storage.getItem(EXPIRES_AT_KEY) || 0)
  let ttlMs = Number(storage.getItem(TTL_MS_KEY) || 0)
  if ((!expiresAt || !ttlMs) && token) {
    const payload = parseJwtPayload(token)
    const exp = Number(payload?.exp || 0)
    const iat = Number(payload?.iat || 0)
    if (!expiresAt && exp > 0) expiresAt = exp * 1000
    if (!ttlMs && exp > iat && iat > 0) ttlMs = (exp - iat) * 1000
  }
  return { expiresAt, ttlMs }
}

export const http = axios.create({
  baseURL: '/api/v1',
  timeout: 20000,
})

http.interceptors.request.use((config) => {
  const token = readToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

let redirecting = false

function describe(error: any): string {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0]
    const field = Array.isArray(first?.loc) ? first.loc[first.loc.length - 1] : ''
    return field ? `参数不正确：${field}` : '参数不正确'
  }
  const status = error?.response?.status
  if (status === 500) return '服务异常，请稍后再试'
  if (status === 502 || status === 504) return '服务暂时不可用，请稍后再试'
  if (error?.code === 'ECONNABORTED') return '请求超时，请重试'
  if (!error?.response) return '网络异常，请检查连接'
  return '操作失败'
}

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const message = describe(error)
    const silentError = Boolean((error?.config as { silentError?: boolean } | undefined)?.silentError)
    if (status === 401) {
      clearSession()
      if (!redirecting && window.location.pathname !== '/login') {
        redirecting = true
        ElMessage.warning(message === '操作失败' ? '登录已过期，请重新登录' : message)
        const redirect = encodeURIComponent(window.location.pathname + window.location.search)
        window.setTimeout(() => {
          window.location.href = `/login?redirect=${redirect}`
        }, 300)
      }
    } else if (!silentError) {
      ElMessage.error(message)
    }
    return Promise.reject(error)
  },
)

export function saveSession(
  token: string,
  user: unknown,
  options?: { remember?: boolean; expiresIn?: number },
): void {
  let target: Storage
  if (typeof options?.remember === 'boolean') {
    target = options.remember ? localStorage : sessionStorage
    clearStorage(options.remember ? sessionStorage : localStorage)
    if (options.remember) {
      target.setItem(REMEMBER_KEY, '1')
    } else {
      target.removeItem(REMEMBER_KEY)
    }
  } else {
    target = activeStorage()
  }
  target.setItem(TOKEN_KEY, token)
  target.setItem(USER_KEY, JSON.stringify(user))
  if (typeof options?.expiresIn === 'number' && options.expiresIn > 0) {
    const ttlMs = options.expiresIn * 1000
    target.setItem(TTL_MS_KEY, String(ttlMs))
    target.setItem(EXPIRES_AT_KEY, String(Date.now() + ttlMs))
  }
}

export function clearSession(): void {
  clearStorage(localStorage)
  clearStorage(sessionStorage)
}

export function readUser<T>(): T | null {
  const raw = activeStorage().getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as T
  } catch {
    return null
  }
}
