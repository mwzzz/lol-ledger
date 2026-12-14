import { defineStore } from 'pinia'

import { PLAYER_PROFILE_KEY, PLAYER_TOKEN_KEY, playerPortalApi } from '@/api/playerPortal'
import type { PlayerPortalProfile } from '@/api/types'

function readStoredProfile(): PlayerPortalProfile | null {
  const raw = localStorage.getItem(PLAYER_PROFILE_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as PlayerPortalProfile
  } catch {
    return null
  }
}

interface State {
  token: string
  profile: PlayerPortalProfile | null
  loading: boolean
}

/** 玩家端独立登录态，与 stores/auth.ts、stores/zjAuth.ts 完全隔离。 */
export const usePlayerAuthStore = defineStore('playerAuth', {
  state: (): State => ({
    token: localStorage.getItem(PLAYER_TOKEN_KEY) || '',
    profile: readStoredProfile(),
    loading: false,
  }),
  getters: {
    isLoggedIn: (state) => Boolean(state.token),
  },
  actions: {
    persist() {
      if (this.token) {
        localStorage.setItem(PLAYER_TOKEN_KEY, this.token)
      } else {
        localStorage.removeItem(PLAYER_TOKEN_KEY)
      }
      if (this.profile) {
        localStorage.setItem(PLAYER_PROFILE_KEY, JSON.stringify(this.profile))
      } else {
        localStorage.removeItem(PLAYER_PROFILE_KEY)
      }
    },
    async loginByToken(token: string) {
      this.loading = true
      try {
        const res = await playerPortalApi.loginByToken(token)
        this.token = res.access_token
        this.profile = res.player
        this.persist()
        return res
      } finally {
        this.loading = false
      }
    },
    async loginByCode(gameId: string, code: string) {
      this.loading = true
      try {
        const res = await playerPortalApi.loginByCode(gameId, code)
        this.token = res.access_token
        this.profile = res.player
        this.persist()
        return res
      } finally {
        this.loading = false
      }
    },
    async fetchMe() {
      const profile = await playerPortalApi.me()
      this.profile = profile
      this.persist()
      return profile
    },
    clear() {
      this.token = ''
      this.profile = null
      this.persist()
    },
    logout() {
      this.clear()
    },
  },
})
