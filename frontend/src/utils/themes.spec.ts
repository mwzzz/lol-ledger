import { describe, expect, it } from 'vitest'

import { DEFAULT_THEME, getThemeMeta, normalizeTheme, THEMES } from './themes'

describe('主题注册', () => {
  it('包含吉卜力森野浅色主题', () => {
    const theme = getThemeMeta('ghibli')

    expect(THEMES.map((item) => item.id)).toContain('ghibli')
    expect(theme.label).toBe('吉卜力·森野')
    expect(theme.isDark).toBe(false)
    expect(theme.isNew).toBe(true)
  })

  it('保留原默认主题并兼容非法存储值', () => {
    expect(normalizeTheme('ghibli')).toBe('ghibli')
    expect(normalizeTheme('removed-theme')).toBe(DEFAULT_THEME)
    expect(normalizeTheme(null)).toBe(DEFAULT_THEME)
  })
})
