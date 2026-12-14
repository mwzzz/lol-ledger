export const PLAYER_PORTAL_HOST = 'jg.mwdec25.cn'

export function isPlayerPortalHost(): boolean {
  return window.location.hostname.toLowerCase() === PLAYER_PORTAL_HOST
}

/** 玩家端登录入口（线上用独立极简域名 https://jg.mwdec25.cn，本地开发沿用当前域名 /p） */
export function playerPortalLoginUrl(): string {
  const host = window.location.hostname.toLowerCase()
  if (host === 'lol.mwdec25.cn' || host === PLAYER_PORTAL_HOST) {
    return `https://${PLAYER_PORTAL_HOST}`
  }
  return `${window.location.origin}/p`
}

/** 玩家专属一键登录链接（线上 https://jg.mwdec25.cn/?t=...，本地 /p?t=...） */
export function playerPortalTokenUrl(token: string): string {
  const host = window.location.hostname.toLowerCase()
  if (host === 'lol.mwdec25.cn' || host === PLAYER_PORTAL_HOST) {
    return `https://${PLAYER_PORTAL_HOST}/?t=${encodeURIComponent(token)}`
  }
  return `${window.location.origin}/p?t=${encodeURIComponent(token)}`
}
