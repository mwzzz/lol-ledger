/** 按评论数量计算玩家墙 ID 颜色深浅等级（5 最深 → 0 最浅）。 */
export function wallHeatTier(count: number, maxCount: number): number {
  if (count <= 0 || maxCount <= 0) return 0
  if (maxCount === 1) return 3
  const ratio = count / maxCount
  if (ratio > 0.82) return 5
  if (ratio > 0.6) return 4
  if (ratio > 0.38) return 3
  if (ratio > 0.18) return 2
  return 1
}

export const LEDGER_REASON_LABELS: Record<string, string> = {
  add_deposit: '充值押金',
  refund: '退押金',
  normal_deduct: '开局扣茶水',
  manual_deduct: '手动扣押',
  transfer_out: '划押转出',
  transfer_in: '划押转入',
  add_bonus: '赠送赠金',
  bonus_void: '撤销赠金',
  session_void: '撤回场次退费',
  settle_win: '记账清包赢钱',
  settle_loss: '记账清包输钱',
  settle_void_in: '撤回清包退回',
  settle_void_out: '撤回清包扣回',
}

export function isLedgerCredit(reason: string): boolean {
  return (
    reason === 'add_deposit' ||
    reason === 'transfer_in' ||
    reason === 'add_bonus' ||
    reason === 'session_void' ||
    reason === 'settle_win' ||
    reason === 'settle_void_in'
  )
}
