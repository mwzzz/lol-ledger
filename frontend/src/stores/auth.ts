import { defineStore } from 'pinia'

import { authApi } from '@/api'
import {
  clearSession,
  isRememberedSession,
  readToken,
  readTokenTiming,
  readUser,
  saveSession,
} from '@/api/http'
import type { AuthUser } from '@/api/types'

interface State {
  token: string
  user: AuthUser | null
  remember: boolean
  loading: boolean
}

const ONE_DAY_MS = 24 * 3600 * 1000
const REFRESH_FAILURE_COOLDOWN_MS = 60 * 1000

let refreshingPromise: Promise<boolean> | null = null
let lastRefreshFailureAt = 0

export const useAuthStore = defineStore('auth', {
  state: (): State => ({
    token: readToken(),
    user: readUser<AuthUser>(),
    remember: isRememberedSession(),
    loading: false,
  }),
  getters: {
    isLoggedIn: (state) => Boolean(state.token),
    isAdmin: (state) => state.user?.role === 'admin' && !state.user?.is_superadmin,
    isSuperadmin: (state) => state.user?.is_superadmin === true,
    canEditLedgerOperator: (state) =>
      state.user?.can_edit_ledger_operator === true && !state.user?.is_superadmin,
    canPaySalary: (state) =>
      state.user?.role === 'admin' &&
      !state.user?.is_superadmin &&
      state.user?.can_pay_salary === true,
    displayName: (state) => state.user?.display_name || state.user?.username || '',
    merchantName: (state) => state.user?.merchant?.name || '',
    merchantLoginCode: (state) => state.user?.merchant?.login_code || '',
  },
  actions: {
    async login(username: string, password: string, remember = false, merchantCode?: string) {
      this.loading = true
      try {
        const data = await authApi.login(username, password, remember, merchantCode)
        const remembered = Boolean(data.remember ?? remember)
        this.token = data.access_token
        this.user = data.user
        this.remember = remembered
        lastRefreshFailureAt = 0
        saveSession(data.access_token, data.user, {
          remember: remembered,
          expiresIn: data.expires_in,
        })
        if (data.user?.merchant?.login_code) {
          localStorage.setItem('lol_last_merchant_code', data.user.merchant.login_code)
        }
        return data
      } finally {
        this.loading = false
      }
    },
    async refreshIfNeeded(): Promise<boolean> {
      if (!this.token || !isRememberedSession()) return false
      const now = Date.now()
      if (now - lastRefreshFailureAt < REFRESH_FAILURE_COOLDOWN_MS) return false

      const { expiresAt, ttlMs } = readTokenTiming()
      if (expiresAt > 0 && ttlMs > 0) {
        const renewAfterMs = Math.min(ONE_DAY_MS, Math.max(ttlMs / 2, 60 * 1000))
        const elapsedMs = ttlMs - (expiresAt - now)
        if (elapsedMs < renewAfterMs) return false
      }

      if (!refreshingPromise) {
        refreshingPromise = authApi
          .refresh()
          .then((data) => {
            this.token = data.access_token
            this.user = data.user
            this.remember = true
            lastRefreshFailureAt = 0
            saveSession(data.access_token, data.user, {
              remember: true,
              expiresIn: data.expires_in,
            })
            return true
          })
          .catch(() => {
            lastRefreshFailureAt = Date.now()
            return false
          })
          .finally(() => {
            refreshingPromise = null
          })
      }
      return refreshingPromise
    },
    async fetchMe() {
      const user = await authApi.me()
      this.user = user
      saveSession(this.token, user)
      return user
    },
    async logout() {
      try {
        await authApi.logout()
      } catch {
        /* 网络失败也要退出 */
      }
      this.token = ''
      this.user = null
      this.remember = false
      clearSession()
    },
    reset() {
      this.token = ''
      this.user = null
      this.remember = false
      clearSession()
    },
  },
})
