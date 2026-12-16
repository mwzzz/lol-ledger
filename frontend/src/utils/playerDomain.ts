export const PLAYER_PORTAL_HOST = 'jg.mwdec25.cn'

/** jg 域名根路径是频道官网，玩家端挂在 /p 下 */
export const PLAYER_HOST_PATH = '/p'

export function isPlayerPortalHost(): boolean {
  return window.location.hostname.toLowerCase() === PLAYER_PORTAL_HOST
}

/** 玩家端登录入口（线上用独立极简域名 https://jg.mwdec25.cn/p，本地开发沿用当前域名 /p） */
export function playerPortalLoginUrl(): string {
  const host = window.location.hostname.toLowerCase()
  if (host === 'lol.mwdec25.cn' || host === PLAYER_PORTAL_HOST) {
    return `https://${PLAYER_PORTAL_HOST}${PLAYER_HOST_PATH}`
  }
  return `${window.location.origin}/p`
}

/** 玩家专属一键登录链接（线上 https://jg.mwdec25.cn/p?t=...，本地 /p?t=...） */
export function playerPortalTokenUrl(token: string): string {
  const host = window.location.hostname.toLowerCase()
  if (host === 'lol.mwdec25.cn' || host === PLAYER_PORTAL_HOST) {
    return `https://${PLAYER_PORTAL_HOST}${PLAYER_HOST_PATH}?t=${encodeURIComponent(token)}`
  }
  return `${window.location.origin}/p?t=${encodeURIComponent(token)}`
}
