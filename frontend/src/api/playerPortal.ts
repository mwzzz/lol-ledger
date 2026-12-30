import axios from 'axios'

import type {
  HonorBoardPayload,
  HonorPeriod,
  HonorProfilePayload,
  HonorReactions,
  HonorReactionType,
  HonorSort,
  Paged,
  PlayerCheckinStatus,
  PlayerCommentItem,
  PlayerCommentsPayload,
  PlayerHonorStatus,
  PlayerLotteryDrawResult,
  PlayerLotteryStatus,
  PlayerPortalLedgerItem,
  PlayerPortalLoginResult,
  PlayerPortalProfile,
  PlayerWallPayload,
} from './types'

import { isPlayerPortalHost, PLAYER_HOST_PATH } from '@/utils/playerDomain'

export const PLAYER_TOKEN_KEY = 'lol_player_token'
export const PLAYER_PROFILE_KEY = 'lol_player_profile'

/**
 * 玩家端专用 axios 实例：令牌与店员端完全隔离；
 * 401 只跳 /p/login，绝不串到店员端登录页。
 */
export const playerHttp = axios.create({
  baseURL: '/api/v1/player-portal',
  timeout: 20000,
})

playerHttp.interceptors.request.use((config) => {
  const token = localStorage.getItem(PLAYER_TOKEN_KEY)
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

let redirecting = false

playerHttp.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401) {
      localStorage.removeItem(PLAYER_TOKEN_KEY)
      localStorage.removeItem(PLAYER_PROFILE_KEY)
      const targetPath = isPlayerPortalHost() ? PLAYER_HOST_PATH : '/p/login'
      if (!redirecting && window.location.pathname !== targetPath) {
        redirecting = true
        window.setTimeout(() => {
          window.location.href = targetPath
        }, 200)
      }
    }
    return Promise.reject(error)
  },
)

export function playerErrorMessage(error: any): string {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  const status = error?.response?.status
  if (status === 401) return '登录已失效，请重新使用专属链接或查询码登录'
  if (status === 403) return '当前操作无权限或门店暂未开放玩家端'
  if (status === 429) return '操作太频繁，请稍后再试'
  if (!error?.response) return '网络异常，请检查连接'
  return '操作失败，请重试'
}

export const playerPortalApi = {
  loginByToken: (token: string) =>
    playerHttp
      .post('/login/token', { token })
      .then((res) => res.data as PlayerPortalLoginResult),
  loginByCode: (game_id: string, code: string) =>
    playerHttp
      .post('/login/code', { game_id, code })
      .then((res) => res.data as PlayerPortalLoginResult),
  me: () => playerHttp.get('/me').then((res) => res.data as PlayerPortalProfile),
  myLedger: (page = 1, page_size = 30) =>
    playerHttp
      .get('/me/ledger', { params: { page, page_size } })
      .then((res) => res.data as Paged<PlayerPortalLedgerItem>),
  fetchSessionMatchImageBlob: (sessionId: number) =>
    playerHttp
      .get(`/me/sessions/${sessionId}/match-image`, { responseType: 'blob' })
      .then((res) => res.data as Blob),
  myCheckin: () =>
    playerHttp.get('/me/checkin').then((res) => res.data as PlayerCheckinStatus),
  myLottery: () =>
    playerHttp.get('/me/lottery').then((res) => res.data as PlayerLotteryStatus),
  drawLottery: () =>
    playerHttp.post('/me/lottery/draw').then((res) => res.data as PlayerLotteryDrawResult),
  myHonor: (period: HonorPeriod = 'season') =>
    playerHttp
      .get('/me/honor', { params: { period } })
      .then((res) => res.data as PlayerHonorStatus),
  honors: (params: { period?: HonorPeriod; sort?: HonorSort; tier?: string; q?: string } = {}) =>
    playerHttp.get('/honors', { params }).then((res) => res.data as HonorBoardPayload),
  honorProfile: (targetPlayerId: number, period: HonorPeriod = 'season') =>
    playerHttp
      .get(`/honors/${targetPlayerId}/profile`, { params: { period } })
      .then((res) => res.data as HonorProfilePayload),
  reactHonor: (targetPlayerId: number, reaction_type: HonorReactionType) =>
    playerHttp
      .post(`/honors/${targetPlayerId}/react`, { reaction_type })
      .then(
        (res) =>
          res.data as {
            target_player_id: number
            reaction_type: HonorReactionType
            reacted: boolean
            reactions: HonorReactions
            my_reactions: HonorReactionType[]
          },
      ),
  updateHonorMotto: (motto: string) =>
    playerHttp
      .put('/me/honor-motto', { motto })
      .then(
        (res) =>
          res.data as {
            player_id: number
            honor_motto: string
            honor_motto_updated_at: string
          },
      ),
  wall: (q = '') =>
    playerHttp
      .get('/wall', { params: q ? { q } : {} })
      .then((res) => res.data as PlayerWallPayload),
  comments: (targetPlayerId: number) =>
    playerHttp
      .get(`/wall/${targetPlayerId}/comments`)
      .then((res) => res.data as PlayerCommentsPayload),
  createComment: (
    targetPlayerId: number,
    payload: {
      content: string
      is_anonymous?: boolean
      parent_id?: number | null
      reply_to_player_id?: number | null
    },
  ) =>
    playerHttp
      .post(`/wall/${targetPlayerId}/comments`, payload)
      .then((res) => res.data as PlayerCommentItem),
  deleteComment: (commentId: number) =>
    playerHttp
      .delete(`/comments/${commentId}`)
      .then((res) => res.data as { ok: boolean; deleted_count: number }),
  toggleLike: (commentId: number) =>
    playerHttp
      .post(`/comments/${commentId}/like`)
      .then((res) => res.data as { comment_id: number; liked: boolean; like_count: number }),
}
