/** 个人快捷键解析、录入校验与匹配工具。 */

export const DEFAULT_OPEN_SESSION_SHORTCUT = 'N'

const MODIFIER_KEYS = new Set(['Control', 'Alt', 'Shift', 'Meta', 'OS'])

const CODE_TO_KEY: Record<string, string> = {
  Backquote: '`',
  Minus: '-',
  Equal: '=',
  BracketLeft: '[',
  BracketRight: ']',
  Backslash: '\\',
  Semicolon: ';',
  Quote: "'",
  Comma: ',',
  Period: '.',
  Slash: '/',
}

const BLOCKED_SINGLE_KEYS = new Set(['/', 'F5', 'F11', 'F12'])

const BLOCKED_CTRL_KEYS = new Set([
  'C',
  'V',
  'X',
  'A',
  'Z',
  'Y',
  'W',
  'R',
  'T',
  'N',
  'L',
  'P',
  'F',
  'H',
  'J',
  'S',
  'O',
  'U',
  'K',
])

const BLOCKED_CTRL_SHIFT_KEYS = new Set(['T', 'N', 'W', 'I', 'J', 'R'])

const VALID_BASE_KEY_RE = /^(?:[A-Z0-9]|F(?:[1-9]|1[0-2])|[`\-=[\]\\;',./])$/

export interface ParsedShortcut {
  ctrl: boolean
  alt: boolean
  shift: boolean
  key: string
}

export interface CaptureResult {
  ok: boolean
  value?: string
  ignore?: boolean
  reason?: string
}

export function extractBaseKey(event: KeyboardEvent): string | null {
  const code = event.code || ''
  if (/^Key[A-Z]$/.test(code)) return code.slice(3)
  if (/^Digit[0-9]$/.test(code)) return code.slice(5)
  if (/^Numpad[0-9]$/.test(code)) return code.slice(6)
  if (/^F(?:[1-9]|1[0-2])$/.test(code)) return code
  if (code in CODE_TO_KEY) return CODE_TO_KEY[code]

  // 兜底：部分虚拟键盘或旧浏览器缺少 code
  if (!code && event.key && event.key.length === 1) {
    const upper = event.key.toUpperCase()
    if (VALID_BASE_KEY_RE.test(upper)) return upper
  }
  return null
}

function formatShortcut(ctrl: boolean, alt: boolean, shift: boolean, key: string): string {
  const parts: string[] = []
  if (ctrl) parts.push('Ctrl')
  if (alt) parts.push('Alt')
  if (shift) parts.push('Shift')
  parts.push(key)
  return parts.join('+')
}

export function parseShortcut(raw: string): ParsedShortcut | null {
  const text = raw.trim()
  if (!text) return null
  const tokens = text.split('+').map((t) => t.trim()).filter(Boolean)
  if (!tokens.length) return null

  let ctrl = false
  let alt = false
  let shift = false
  let key = ''

  for (let i = 0; i < tokens.length; i += 1) {
    const token = tokens[i]
    const upper = token.toUpperCase()
    if (i < tokens.length - 1) {
      if (upper === 'CTRL') ctrl = true
      else if (upper === 'ALT') alt = true
      else if (upper === 'SHIFT') shift = true
      else return null
    } else {
      key = upper === 'CTRL' || upper === 'ALT' || upper === 'SHIFT' ? '' : upper
    }
  }

  if (!key || !VALID_BASE_KEY_RE.test(key)) return null
  return { ctrl, alt, shift, key }
}

function blockedReason(parsed: ParsedShortcut): string | null {
  const { ctrl, alt, shift, key } = parsed
  if (!ctrl && !alt && shift) {
    return '不支持单独 Shift 组合键，请直接按单键或配合 Ctrl / Alt'
  }
  if (!ctrl && !alt && !shift) {
    if (key === '/') return '「/」已固定用于「搜玩家」，请换一个按键'
    if (BLOCKED_SINGLE_KEYS.has(key)) return `「${key}」为浏览器保留功能键，请换一个按键`
  }
  if (ctrl && !alt && !shift) {
    if (key === 'K') return '「Ctrl+K」已固定用于「搜玩家」，请换一个按键'
    if (BLOCKED_CTRL_KEYS.has(key)) return `「Ctrl+${key}」与浏览器常用快捷键冲突，请换一个组合`
  }
  if (ctrl && !alt && shift && BLOCKED_CTRL_SHIFT_KEYS.has(key)) {
    return `「Ctrl+Shift+${key}」与浏览器常用快捷键冲突，请换一个组合`
  }
  return null
}

export function isValidShortcut(value: string): boolean {
  if (value === '') return true
  const parsed = parseShortcut(value)
  if (!parsed) return false
  return blockedReason(parsed) === null
}

export function captureShortcut(event: KeyboardEvent): CaptureResult {
  if (event.isComposing) return { ok: false, ignore: true }
  if (MODIFIER_KEYS.has(event.key)) return { ok: false, ignore: true }

  const key = extractBaseKey(event)
  if (!key) {
    return {
      ok: false,
      reason: '不支持该按键（请使用字母、数字、F1–F10 或常见标点，支持配合 Ctrl / Alt）',
    }
  }

  const ctrl = Boolean(event.ctrlKey || event.metaKey)
  const alt = Boolean(event.altKey)
  const shift = Boolean(event.shiftKey)
  const parsed: ParsedShortcut = { ctrl, alt, shift, key }
  const reason = blockedReason(parsed)
  if (reason) return { ok: false, reason }

  return { ok: true, value: formatShortcut(ctrl, alt, shift, key) }
}

export function matchesShortcut(
  event: KeyboardEvent,
  shortcut: string,
  isEditable: boolean,
): boolean {
  if (!shortcut || event.isComposing) return false
  const parsed = parseShortcut(shortcut)
  if (!parsed) return false

  // 单键（无 Ctrl/Alt）在输入框内不触发，避免打字误开弹窗
  if (!parsed.ctrl && !parsed.alt && isEditable) return false

  const ctrl = Boolean(event.ctrlKey || event.metaKey)
  const alt = Boolean(event.altKey)
  const shift = Boolean(event.shiftKey)
  if (ctrl !== parsed.ctrl || alt !== parsed.alt || shift !== parsed.shift) {
    return false
  }
  const key = extractBaseKey(event)
  return key === parsed.key
}
