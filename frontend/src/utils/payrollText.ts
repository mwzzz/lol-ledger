import { ElMessage } from 'element-plus'

import type { OperatorSummaryRow, SalaryPayMethod, SummaryTotals } from '@/api/types'
import { formatYuanShort } from '@/utils/money'

export function momentDate(text: string): string {
  return `${Number(text.slice(5, 7))}月${Number(text.slice(8, 10))}日`
}

export function momentLabel(text: string): string {
  const date = momentDate(text)
  const hhmm = text.slice(11, 16)
  if (!hhmm) return date
  const ss = text.slice(17, 19)
  return `${date}${hhmm}${ss && ss !== '00' ? `:${ss}` : ''}`
}

function displayWidth(text: string): number {
  let width = 0
  for (const ch of text) {
    const code = ch.codePointAt(0) || 0
    const wide =
      (code >= 0x1100 && code <= 0x115f) ||
      (code >= 0x2e80 && code <= 0x303e) ||
      (code >= 0x3041 && code <= 0x33ff) ||
      (code >= 0x3400 && code <= 0x4dbf) ||
      (code >= 0x4e00 && code <= 0x9fff) ||
      (code >= 0xac00 && code <= 0xd7a3) ||
      (code >= 0xf900 && code <= 0xfaff) ||
      (code >= 0xfe30 && code <= 0xfe6f) ||
      (code >= 0xff00 && code <= 0xff60) ||
      (code >= 0xffe0 && code <= 0xffe6)
    width += wide ? 2 : 1
  }
  return width
}

function padWidth(text: string, target: number): string {
  let out = text
  let width = displayWidth(text)
  while (width < target) {
    if (target - width >= 2) {
      out += '　'
      width += 2
    } else {
      out += ' '
      width += 1
    }
  }
  return out
}

export function buildPayrollTexts(params: {
  dateFrom: string
  dateTo: string
  rows: OperatorSummaryRow[]
  totals: SummaryTotals
  methodByUserId?: Record<number, SalaryPayMethod>
}): { payroll: string; income: string } {
  const { dateFrom, dateTo, rows, totals, methodByUserId } = params

  const payInRows = rows
    .filter((row) => row.cash_diff_cents > 0)
    .slice()
    .sort((a, b) => b.cash_diff_cents - a.cash_diff_cents || (a.user?.id ?? 0) - (b.user?.id ?? 0))
  const payOutRows = rows
    .filter((row) => row.cash_diff_cents < 0)
    .slice()
    .sort((a, b) => a.cash_diff_cents - b.cash_diff_cents || (a.user?.id ?? 0) - (b.user?.id ?? 0))
  const wageRows = rows
    .filter((row) => row.dividend_cents > 0)
    .slice()
    .sort((a, b) => b.dividend_cents - a.dividend_cents || (a.user?.id ?? 0) - (b.user?.id ?? 0))

  const nameOf = (row: OperatorSummaryRow) =>
    row.user?.display_name || row.user?.username || '未知'
  const methodOf = (row: OperatorSummaryRow): SalaryPayMethod => {
    const uid = row.user?.id
    if (uid != null && methodByUserId && methodByUserId[uid]) {
      return methodByUserId[uid]
    }
    return row.salary_pay_method === 'deposit' ? 'deposit' : 'wechat'
  }

  const allNamedRows = [...payInRows, ...payOutRows, ...wageRows]
  const nameWidth = Math.max(0, ...allNamedRows.map((row) => displayWidth(nameOf(row))))

  const sections: string[] = [
    `📊 ${momentDate(dateFrom)} · 差额与工资单`,
    `时段：${momentLabel(dateFrom)} ～ ${momentLabel(dateTo)}`,
    '──────────────',
  ]

  if (payInRows.length) {
    sections.push('🟢 应交明细')
    for (const row of payInRows) {
      sections.push(`· ${padWidth(nameOf(row), nameWidth)}　　¥${formatYuanShort(row.cash_diff_cents)}`)
    }
  }

  if (payOutRows.length) {
    if (payInRows.length) sections.push('')
    sections.push('🔴 应补明细')
    for (const row of payOutRows) {
      sections.push(`· ${padWidth(nameOf(row), nameWidth)}　　¥${formatYuanShort(-row.cash_diff_cents)}`)
    }
  }

  if (!payInRows.length && !payOutRows.length) {
    sections.push('（本时段无应交或应补差额）')
  }

  const totalInCents = payInRows.reduce((sum, row) => sum + row.cash_diff_cents, 0)
  const totalOutCents = payOutRows.reduce((sum, row) => sum + -row.cash_diff_cents, 0)
  sections.push('──────────────')
  sections.push(
    `应交合计 ¥${formatYuanShort(totalInCents)} ｜ 应补合计 ¥${formatYuanShort(totalOutCents)}`,
  )

  sections.push('')
  sections.push('💰 工资明细')
  if (wageRows.length) {
    let wechatTotal = 0
    let depositTotal = 0
    for (const row of wageRows) {
      const m = methodOf(row)
      if (m === 'wechat') wechatTotal += row.dividend_cents
      else depositTotal += row.dividend_cents
      const tag = m === 'wechat' ? '微信' : '押金'
      sections.push(
        `· ${padWidth(nameOf(row), nameWidth)}　　¥${formatYuanShort(row.dividend_cents)}（${tag}）`,
      )
    }
    const wageTotal = wechatTotal + depositTotal
    sections.push('──────────────')
    if (wechatTotal > 0 && depositTotal > 0) {
      sections.push(
        `工资合计 ¥${formatYuanShort(wageTotal)}（微信 ¥${formatYuanShort(wechatTotal)} ｜ 押金 ¥${formatYuanShort(depositTotal)}）`,
      )
    } else if (wechatTotal > 0) {
      sections.push(`工资合计 ¥${formatYuanShort(wageTotal)}（全部微信转账）`)
    } else {
      sections.push(`工资合计 ¥${formatYuanShort(wageTotal)}（全部押金入账）`)
    }
  } else {
    sections.push('（本时段暂无应发工资）')
  }

  const channelIncomeCents = (totals.tea_cents || 0) - (totals.dividend_cents || 0)
  const incomeLine = `${momentDate(dateFrom)}频道收入${formatYuanShort(channelIncomeCents)}元`
  return {
    payroll: sections.join('\n'),
    income: incomeLine,
  }
}

export async function copyPlainText(text: string, successMsg: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(successMsg)
    return true
  } catch {
    // fallback for non-secure http / wechat webview
  }
  const el = document.createElement('textarea')
  el.value = text
  el.setAttribute('readonly', '')
  el.style.position = 'fixed'
  el.style.opacity = '0'
  document.body.appendChild(el)
  el.select()
  let ok = false
  try {
    ok = document.execCommand('copy')
  } catch {
    ok = false
  }
  document.body.removeChild(el)
  if (ok) {
    ElMessage.success(successMsg)
  } else {
    ElMessage.warning('复制失败，请长按文本手动复制')
  }
  return ok
}
