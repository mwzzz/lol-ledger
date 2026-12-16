export type ThemeId = 'dark' | 'light' | 'warm' | 'kawaii' | 'ghibli'

export interface ThemeMeta {
  id: ThemeId
  label: string
  desc: string
  isDark: boolean
  swatchBg: string
  swatchAccent: string
  isNew?: boolean
}

export const DEFAULT_THEME: ThemeId = 'warm'
/** 每次新增主题时更新此版本号，所有尚未点开过主题菜单的浏览器会自动亮起小红点 */
export const THEME_ANNOUNCEMENT_VERSION = '2026-12-16-ghibli'

export const THEMES: ThemeMeta[] = [
  {
    id: 'warm',
    label: '暖纸护眼',
    desc: '米白低蓝光（默认）',
    isDark: false,
    swatchBg: '#f3ede2',
    swatchAccent: '#1f7a7a',
  },
  {
    id: 'light',
    label: '清爽白',
    desc: '明亮简洁',
    isDark: false,
    swatchBg: '#f3f5fa',
    swatchAccent: '#3b82f6',
  },
  {
    id: 'kawaii',
    label: '可爱极简',
    desc: '暖白粉彩轻弹跳',
    isDark: false,
    swatchBg: '#fff7ed',
    swatchAccent: '#f9a8d4',
  },
  {
    id: 'ghibli',
    label: '吉卜力·森野',
    desc: '奶油纸感与草木青',
    isDark: false,
    swatchBg: '#f7f0dc',
    swatchAccent: '#587b52',
    isNew: true,
  },
  {
    id: 'dark',
    label: '暗夜蓝',
    desc: '深色专业终端',
    isDark: true,
    swatchBg: '#0c0f16',
    swatchAccent: '#4f8cff',
  },
]

const VALID_IDS = new Set<string>(THEMES.map((t) => t.id))

export function normalizeTheme(value: unknown): ThemeId {
  return typeof value === 'string' && VALID_IDS.has(value) ? (value as ThemeId) : DEFAULT_THEME
}

export function getThemeMeta(id: ThemeId): ThemeMeta {
  return THEMES.find((t) => t.id === id) || THEMES[0]
}
