import axios from 'axios'
import { http } from './http'
import type {
  AccountMaintenanceSummary,
  AccountRow,
  AiMatchRecognizePayload,
  AiRecognizePayload,
  AiStatus,
  AuthUser,
  ChannelFinanceConfig,
  ChannelFinanceEntry,
  ChannelFinanceExpensePreset,
  ChannelFinanceListPayload,
  ChannelFinanceVoucher,
  CheckinConfig,
  CheckinMilestone,
  CheckinOverviewPayload,
  CheckinRewardRow,
  DeletedPlayerRow,
  HonorBoardPayload,
  HonorConfig,
  HonorPeriod,
  HonorSort,
  LedgerEntryRow,
  LotteryConfig,
  LotteryDrawRow,
  LotteryGrantRow,
  LotteryOverviewPayload,
  LotteryPrizeSlot,
  LotteryPrizeType,
  MatchLookupDetailPayload,
  MatchLookupListPayload,
  MatchLookupStatus,
  MerchantPurgePreview,
  MerchantPurgeResult,
  OperatorCashSummary,
  OperatorOption,
  OperatorSummary,
  OverviewPayload,
  Paged,
  PlatformMerchantRow,
  QueueEntry,
  QueuePayload,
  QueueStatus,
  PlayerCommentsPayload,
  PlayerGroup,
  PlayerImportResult,
  PlayerListPayload,
  PlayerOption,
  PlayerPortalCredential,
  PlayerRow,
  PlayerWallPayload,
  PreviewPayload,
  PurgePlayerResult,
  RechargeCampaign,
  ReconcilePayload,
  RosterEntry,
  RosterPayload,
  SalaryPreview,
  SalaryPayResult,
  SalaryNextWindow,
  SalaryPayMethod,
  SalaryQuickBootstrap,
  SalaryRecordsPayload,
  SessionRow,
  SettingsPayload,
  SettlePreviewPayload,
  SinceLastPayWindow,
  ToolItemRow,
  ToolListRow,
  ToolListsPayload,
  WorkbenchTable,
} from './types'

type Query = Record<string, string | number | boolean | undefined | null>

function filenameFromDisposition(value: unknown): string {
  const text = typeof value === 'string' ? value : ''
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(text)?.[1]
  if (encoded) {
    try {
      return decodeURIComponent(encoded)
    } catch {
      return encoded
    }
  }
  return /filename="?([^";]+)"?/i.exec(text)?.[1] || ''
}

export const authApi = {
  merchantHint: (code: string) =>
    http
      .get('/auth/merchant-hint', {
        params: { code },
        silentError: true,
      } as any)
      .then((res) => res.data as { code: string; name: string; is_platform: boolean }),
  login: (username: string, password: string, remember = false, merchant_code?: string) =>
    http
      .post(
        '/auth/login',
        {
          username,
          password,
          remember,
          ...(merchant_code ? { merchant_code } : {}),
        },
        { silentError: true } as any,
      )
      .then(
        (res) =>
          res.data as {
            access_token: string
            expires_in: number
            remember: boolean
            user: AuthUser
          },
      ),
  refresh: () =>
    http
      .post('/auth/refresh', null, { silentError: true } as any)
      .then(
        (res) =>
          res.data as {
            access_token: string
            expires_in: number
            remember: boolean
            user: AuthUser
          },
      ),
  me: () => http.get('/auth/me').then((res) => res.data as AuthUser),
  changePassword: (old_password: string, new_password: string) =>
    http.post('/auth/password', { old_password, new_password }),
  logout: () => http.post('/auth/logout'),
}

export const playerApi = {
  list: (params: Query) => http.get('/players', { params }).then((res) => res.data as PlayerListPayload),
  options: (params: Query) =>
    http.get('/players/options', { params }).then((res) => res.data as PlayerOption[]),
  get: (id: number) => http.get(`/players/${id}`).then((res) => res.data as PlayerRow),
  ledger: (id: number, params: Query) =>
    http.get(`/players/${id}/ledger`, { params }).then((res) => res.data as Paged<LedgerEntryRow>),
  create: (payload: Record<string, unknown>) =>
    http.post('/players', payload).then((res) => res.data as PlayerRow),
  update: (id: number, payload: Record<string, unknown>) =>
    http.patch(`/players/${id}`, payload).then((res) => res.data as PlayerRow),
  remove: (id: number) => http.delete(`/players/${id}`),
  listDeleted: (params: Query) =>
    http.get('/players/deleted', { params }).then((res) => res.data as Paged<DeletedPlayerRow>),
  deletedDetail: (id: number) =>
    http.get(`/players/deleted/${id}`).then((res) => res.data as PlayerRow),
  deletedLedger: (id: number, params: Query) =>
    http
      .get(`/players/deleted/${id}/ledger`, { params })
      .then((res) => res.data as Paged<LedgerEntryRow>),
  restoreDeleted: (id: number) =>
    http.post(`/players/deleted/${id}/restore`).then((res) => res.data as PlayerRow),
  purgeDeleted: (id: number) =>
    http.delete(`/players/deleted/${id}`).then((res) => res.data as PurgePlayerResult),
  importFile: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http
      .post('/players/import', form)
      .then((res) => res.data as PlayerImportResult)
  },
  exportFile: () =>
    http.get('/players/export', { responseType: 'blob' }).then((res) => ({
      blob: res.data as Blob,
      filename: filenameFromDisposition(res.headers['content-disposition']) || '玩家库.xlsx',
    })),
}

export const playerGroupApi = {
  list: () => http.get('/player-groups').then((res) => res.data as PlayerGroup[]),
  create: (name: string, player_ids: number[] = []) =>
    http.post('/player-groups', { name, player_ids }).then((res) => res.data as PlayerGroup),
  update: (id: number, payload: { name?: string; player_ids?: number[] }) =>
    http.patch(`/player-groups/${id}`, payload).then((res) => res.data as PlayerGroup),
  remove: (id: number) => http.delete(`/player-groups/${id}`),
  addMember: (groupId: number, playerId: number) =>
    http
      .post(`/player-groups/${groupId}/members/${playerId}`)
      .then((res) => res.data as PlayerGroup),
  removeMember: (groupId: number, playerId: number) =>
    http
      .delete(`/player-groups/${groupId}/members/${playerId}`)
      .then((res) => res.data as PlayerGroup),
}

export const moneyApi = {
  addDeposit: (id: number, amount_cents: number, note = '') =>
    http
      .post(`/players/${id}/deposits`, { amount_cents, note })
      .then((res) => res.data as {
        entry: LedgerEntryRow
        bonus_entry: LedgerEntryRow | null
        campaign: RechargeCampaign | null
        player: PlayerRow
      }),
  addBonus: (id: number, amount_cents: number, note = '') =>
    http
      .post(`/players/${id}/bonus`, { amount_cents, note })
      .then((res) => res.data as { entry: LedgerEntryRow; player: PlayerRow }),
  voidBonus: (entryId: number, note = '') =>
    http
      .post(`/ledger/entries/${entryId}/void-bonus`, { note })
      .then((res) => res.data as { entry: LedgerEntryRow; player: PlayerRow }),
  changeOperator: (entryId: number, operator_id: number) =>
    http
      .patch(`/ledger/entries/${entryId}/operator`, { operator_id })
      .then((res) => res.data as { entry: LedgerEntryRow }),
  deleteBonus: (id: number, note = '') =>
    http
      .post(`/players/${id}/bonus/delete`, { note })
      .then((res) => res.data as { entry: LedgerEntryRow; player: PlayerRow }),
  refund: (id: number, amount_cents: number, note = '') =>
    http
      .post(`/players/${id}/refunds`, { amount_cents, note })
      .then((res) => res.data as { entry: LedgerEntryRow; player: PlayerRow }),
  transfer: (from_player_id: number, to_player_id: number, amount_cents: number, note = '') =>
    http.post('/transfers', { from_player_id, to_player_id, amount_cents, note }).then((res) => res.data),
}

export const campaignApi = {
  list: () =>
    http.get('/settings/recharge-campaigns').then((res) => res.data as RechargeCampaign[]),
  create: (payload: { threshold_cents: number; bonus_cents: number }) =>
    http
      .post('/settings/recharge-campaigns', payload)
      .then((res) => res.data as RechargeCampaign),
  update: (id: number, payload: { threshold_cents: number; bonus_cents: number }) =>
    http
      .patch(`/settings/recharge-campaigns/${id}`, payload)
      .then((res) => res.data as RechargeCampaign),
  remove: (id: number) => http.delete(`/settings/recharge-campaigns/${id}`),
}

export const summaryApi = {
  operators: (date_from?: string, date_to?: string, actual?: boolean) =>
    http
      .get('/summary/operators', {
        params: { date_from, date_to, ...(actual ? { actual: true } : {}) },
      })
      .then((res) => res.data as OperatorSummary),
  accountMaintenance: (date_from?: string, date_to?: string) =>
    http
      .get('/summary/account-maintenance', { params: { date_from, date_to } })
      .then((res) => res.data as AccountMaintenanceSummary),
  sinceLastPay: () =>
    http.get('/summary/since-last-pay').then((res) => res.data as SinceLastPayWindow),
}

export const salaryApi = {
  preview: (date_from: string, date_to: string) =>
    http
      .get('/salary/preview', { params: { date_from, date_to } })
      .then((res) => res.data as SalaryPreview),
  nextWindow: () =>
    http.get('/salary/next-window').then((res) => res.data as SalaryNextWindow),
  bind: (user_id: number, player_id: number | null, pay_method: SalaryPayMethod = 'deposit') =>
    http
      .post('/salary/bind', { user_id, player_id, pay_method })
      .then(
        (res) =>
          res.data as {
            user_id: number
            salary_pay_method: SalaryPayMethod
            salary_player_id: number | null
          },
      ),
  pay: (payload: { date_from: string; date_to: string; user_ids: number[]; note?: string }) =>
    http.post('/salary/pay', payload).then((res) => res.data as SalaryPayResult),
  void: (batch_id: string, note?: string) =>
    http
      .post('/salary/void', { batch_id, note })
      .then(
        (res) =>
          res.data as {
            batch_id: string
            total_cents: number
            refund_total_cents?: number
            wechat_voided_total_cents?: number
          },
      ),
  records: (params: Query = {}) =>
    http.get('/salary/records', { params }).then((res) => res.data as SalaryRecordsPayload),
  ensureQuickLink: (reset = false) =>
    http.post('/salary/quick-link', { reset }).then((res) => res.data as { token: string }),
}

const quickHttp = axios.create({
  baseURL: '/api/v1',
  timeout: 20000,
})

export const quickSalaryApi = {
  bootstrap: (token: string, params?: { date_from?: string; date_to?: string }) =>
    quickHttp
      .get('/salary/quick/bootstrap', {
        params,
        headers: { 'X-Salary-Token': token },
      })
      .then((res) => res.data as SalaryQuickBootstrap),
  pay: (
    token: string,
    payload: { date_from: string; date_to: string; user_ids: number[]; note?: string },
  ) =>
    quickHttp
      .post('/salary/quick/pay', payload, {
        headers: { 'X-Salary-Token': token },
      })
      .then((res) => res.data as SalaryPayResult),
  playerOptions: (token: string, params: { keyword?: string; limit?: number } = {}) =>
    quickHttp
      .get('/salary/quick/players', {
        params,
        headers: { 'X-Salary-Token': token },
      })
      .then((res) => res.data as PlayerOption[]),
  bind: (
    token: string,
    user_id: number,
    player_id: number | null,
    pay_method: SalaryPayMethod = 'deposit',
  ) =>
    quickHttp
      .post(
        '/salary/quick/bind',
        { user_id, player_id, pay_method },
        {
          headers: { 'X-Salary-Token': token },
        },
      )
      .then(
        (res) =>
          res.data as {
            user_id: number
            salary_pay_method: SalaryPayMethod
            salary_player_id: number | null
          },
      ),
}

export const sessionApi = {
  list: (params: Query) =>
    http.get('/sessions', { params }).then((res) => res.data as Paged<SessionRow>),
  preview: (player_ids: number[], tea_fee_cents: number) =>
    http
      .post('/sessions/preview', { player_ids, tea_fee_cents })
      .then((res) => res.data as PreviewPayload),
  create: (payload: Record<string, unknown>) =>
    http.post('/sessions', payload).then((res) => res.data as SessionRow),
  previewSettle: (
    winner_ids: number[],
    loser_ids: number[],
    tea_only_ids: number[] = [],
    skip_tea = false,
    external_game_id?: string | null,
    opts?: { settle_stake_cents?: number | null; tea_fee_cents?: number | null },
  ) =>
    http
      .post('/sessions/settle/preview', {
        winner_ids,
        loser_ids,
        tea_only_ids,
        skip_tea,
        external_game_id: external_game_id || null,
        ...(opts?.settle_stake_cents !== undefined
          ? { settle_stake_cents: opts.settle_stake_cents }
          : {}),
        ...(opts?.tea_fee_cents !== undefined ? { tea_fee_cents: opts.tea_fee_cents } : {}),
      })
      .then((res) => res.data as SettlePreviewPayload),
  createSettle: (payload: {
    winner_ids: number[]
    loser_ids: number[]
    tea_only_ids?: number[]
    skip_tea?: boolean
    external_game_id?: string | null
    settle_stake_cents?: number | null
    tea_fee_cents?: number | null
    name?: string
    played_at?: string
    note?: string
  }) => http.post('/sessions/settle', payload).then((res) => res.data as SessionRow),
  void: (id: number, note = '') =>
    http
      .post(`/sessions/${id}/void`, { note })
      .then((res) => res.data as { voided: boolean; session_id: number; restored_player_count: number }),
  restore: (id: number, note = '') =>
    http
      .post(`/sessions/${id}/restore`, { note })
      .then((res) => res.data as { restored: boolean; session_id: number; charged_player_count: number }),
  uploadMatchImage: (id: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http
      .post(`/sessions/${id}/match-image`, form)
      .then((res) => res.data as { session_id: number; has_match_image: boolean; match_image_expired: boolean })
  },
  fetchMatchImageBlob: (id: number) =>
    http.get(`/sessions/${id}/match-image`, { responseType: 'blob' }).then((res) => res.data as Blob),
}

export const recordApi = {
  deposits: (params: Query) =>
    http.get('/records/deposits', { params }).then((res) => res.data as Paged<LedgerEntryRow>),
  sessions: (params: Query) =>
    http.get('/records/sessions', { params }).then((res) => res.data as Paged<SessionRow>),
  operators: () =>
    http.get('/records/operators').then((res) => res.data as OperatorOption[]),
  operatorSummary: (params: { operator_id: number; date_from?: string; date_to?: string }) =>
    http
      .get('/records/operator-summary', { params })
      .then((res) => res.data as OperatorCashSummary),
}

export const overviewApi = {
  get: () => http.get('/overview').then((res) => res.data as OverviewPayload),
  reconcile: () => http.get('/reconcile').then((res) => res.data as ReconcilePayload),
}

export const settingsApi = {
  get: () => http.get('/settings').then((res) => res.data as SettingsPayload),
  update: (payload: Partial<SettingsPayload>) =>
    http.patch('/settings', payload).then((res) => res.data as SettingsPayload),
  getToolsOrder: () =>
    http.get('/settings/tools-order').then((res) => res.data as { order: string[] }),
  saveToolsOrder: (order: string[]) =>
    http.put('/settings/tools-order', { order }).then((res) => res.data as { order: string[] }),
}

export const accountApi = {
  list: () => http.get('/users').then((res) => res.data as AccountRow[]),
  create: (payload: Record<string, unknown>) =>
    http.post('/users', payload).then((res) => res.data as AccountRow),
  update: (id: number, payload: Record<string, unknown>) =>
    http.patch(`/users/${id}`, payload).then((res) => res.data as AccountRow),
  remove: (id: number) =>
    http
      .delete(`/users/${id}`)
      .then((res) => res.data as { id: number; username: string; mode: 'deleted' | 'archived' }),
  resetPassword: (id: number, new_password: string) =>
    http.post(`/users/${id}/password`, { new_password }),
}

export const toolListApi = {
  list: () => http.get('/tools/name-lists').then((res) => res.data as ToolListsPayload),
  createList: (name: string) =>
    http.post('/tools/name-lists', { name }).then((res) => res.data as ToolListRow),
  renameList: (id: number, name: string) =>
    http.patch(`/tools/name-lists/${id}`, { name }).then((res) => res.data as ToolListRow),
  deleteList: (id: number) => http.delete(`/tools/name-lists/${id}`),
  moveList: (id: number, direction: 'up' | 'down') =>
    http
      .post(`/tools/name-lists/${id}/move`, { direction })
      .then((res) => res.data as ToolListsPayload),
  createItem: (listId: number, content: string, note = '') =>
    http
      .post(`/tools/name-lists/${listId}/items`, { content, note })
      .then((res) => res.data as ToolItemRow),
  updateItem: (listId: number, itemId: number, payload: { content?: string; note?: string }) =>
    http
      .patch(`/tools/name-lists/${listId}/items/${itemId}`, payload)
      .then((res) => res.data as ToolItemRow),
  deleteItem: (listId: number, itemId: number) =>
    http.delete(`/tools/name-lists/${listId}/items/${itemId}`),
  moveItem: (listId: number, itemId: number, direction: 'up' | 'down') =>
    http
      .post(`/tools/name-lists/${listId}/items/${itemId}/move`, { direction })
      .then((res) => res.data as ToolItemRow),
}

export const rosterApi = {
  get: () => http.get('/tools/roster').then((res) => res.data as RosterPayload),
  updateTitle: (title: string) =>
    http.patch('/tools/roster/title', { title }).then((res) => res.data as RosterPayload),
  addColumn: (label: string) =>
    http.post('/tools/roster/columns', { label }).then((res) => res.data as RosterPayload),
  renameColumn: (colKey: string, label: string) =>
    http
      .patch(`/tools/roster/columns/${encodeURIComponent(colKey)}`, { label })
      .then((res) => res.data as RosterPayload),
  deleteColumn: (colKey: string) =>
    http
      .delete(`/tools/roster/columns/${encodeURIComponent(colKey)}`)
      .then((res) => res.data as RosterPayload),
  createEntry: (payload: {
    game_id?: string
    rank_text?: string
    role_text?: string
    extra_values?: Record<string, string>
  } = {}) => http.post('/tools/roster/entries', payload).then((res) => res.data as RosterEntry),
  updateEntry: (
    entryId: number,
    payload: {
      game_id?: string
      rank_text?: string
      role_text?: string
      extra_values?: Record<string, string>
    },
  ) =>
    http
      .patch(`/tools/roster/entries/${entryId}`, payload)
      .then((res) => res.data as RosterEntry),
  deleteEntry: (entryId: number) => http.delete(`/tools/roster/entries/${entryId}`),
  clearEntries: () =>
    http
      .delete('/tools/roster/entries')
      .then((res) => res.data as RosterPayload & { cleared_count?: number }),
  sort: (by: string) =>
    http.post('/tools/roster/sort', { by }).then((res) => res.data as RosterPayload),
  uploadPoster: (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return http.post('/tools/roster/poster', fd).then((res) => res.data as RosterPayload)
  },
  deletePoster: () =>
    http.delete('/tools/roster/poster').then((res) => res.data as RosterPayload),
  fetchPosterBlob: () =>
    http
      .get('/tools/roster/poster', { responseType: 'blob', params: { _t: Date.now() } })
      .then((res) => res.data as Blob),
}

export const queueApi = {
  list: (day?: string) =>
    http.get('/queue', { params: day ? { day } : {} }).then((res) => res.data as QueuePayload),
  snapshot: (day?: string) =>
    http
      .get('/queue/snapshot', { params: day ? { day } : {} })
      .then((res) => res.data as QueuePayload),
  create: (payload: { game_id: string; note?: string }) =>
    http.post('/queue', payload).then((res) => res.data as QueueEntry),
  setStatus: (id: number, status: QueueStatus) =>
    http.patch(`/queue/${id}`, { status }).then((res) => res.data as QueueEntry),
}

export const platformApi = {
  merchants: () =>
    http.get('/platform/merchants').then((res) => res.data as PlatformMerchantRow[]),
  createMerchant: (payload: Record<string, unknown>) =>
    http
      .post('/platform/merchants', payload)
      .then((res) => res.data as { merchant: PlatformMerchantRow; admin: AccountRow | null }),
  updateMerchant: (id: number, payload: Record<string, unknown>) =>
    http.patch(`/platform/merchants/${id}`, payload).then((res) => res.data as PlatformMerchantRow),
  users: (merchantId: number) =>
    http
      .get(`/platform/merchants/${merchantId}/users`)
      .then((res) => res.data as AccountRow[]),
  createUser: (merchantId: number, payload: Record<string, unknown>) =>
    http
      .post(`/platform/merchants/${merchantId}/users`, payload)
      .then((res) => res.data as AccountRow),
  updateUser: (id: number, payload: Record<string, unknown>) =>
    http.patch(`/platform/users/${id}`, payload).then((res) => res.data as AccountRow),
  resetPassword: (id: number, new_password: string) =>
    http.post(`/platform/users/${id}/password`, { new_password }),
  purgePreview: (id: number) =>
    http
      .get(`/platform/merchants/${id}/purge-preview`)
      .then((res) => res.data as MerchantPurgePreview),
  purge: (id: number, payload: { confirm_name: string; note?: string }) =>
    http
      .post(`/platform/merchants/${id}/purge`, payload)
      .then((res) => res.data as MerchantPurgeResult),
  deleteMerchant: (id: number, confirm_name: string) =>
    http
      .post(`/platform/merchants/${id}/delete`, { confirm_name })
      .then((res) => res.data as { id: number; name: string; login_code: string }),
}

export const aiApi = {
  status: () => http.get('/ai/status').then((res) => res.data as AiStatus),
  recognize: (file: File, signal?: AbortSignal) => {
    const form = new FormData()
    form.append('file', file)
    return http
      .post('/ai/recognize-players', form, { signal })
      .then((res) => res.data as AiRecognizePayload)
  },
  recognizeMatch: (file: File, signal?: AbortSignal) => {
    const form = new FormData()
    form.append('file', file)
    return http
      .post('/ai/recognize-match', form, { signal })
      .then((res) => res.data as AiMatchRecognizePayload)
  },
}

export const matchLookupApi = {
  status: () => http.get('/match-lookup/status').then((res) => res.data as MatchLookupStatus),
  matches: (payload: {
    nickname: string
    area_id?: number
    all_count?: number
    force_refresh?: boolean
  }) => http.post('/match-lookup/matches', payload).then((res) => res.data as MatchLookupListPayload),
  detail: (payload: {
    open_id: string
    game_id: string
    area_id?: number
    force_refresh?: boolean
  }) => http.post('/match-lookup/detail', payload).then((res) => res.data as MatchLookupDetailPayload),
}

export const workbenchApi = {
  tables: () => http.get('/workbench/tables').then((res) => res.data as WorkbenchTable[]),
  createTable: (payload: { name?: string; player_ids?: number[] } = {}) =>
    http.post('/workbench/tables', payload).then((res) => res.data as WorkbenchTable),
  updateTable: (id: number, payload: { name?: string; player_ids?: number[] }) =>
    http.patch(`/workbench/tables/${id}`, payload).then((res) => res.data as WorkbenchTable),
  deleteTable: (id: number) =>
    http.delete(`/workbench/tables/${id}`).then((res) => res.data as { ok: boolean }),
}

export const channelFinanceApi = {
  list: (params: {
    date_from?: string
    date_to?: string
    kind?: 'all' | 'income' | 'expense'
    status?: 'all' | 'live' | 'voided'
    q?: string
    page?: number
    page_size?: number
  } = {}) =>
    http.get('/channel-finance', { params }).then((res) => res.data as ChannelFinanceListPayload),
  updateConfig: (payload: {
    opening_balance_cents?: number
    opening_note?: string
    expense_presets?: ChannelFinanceExpensePreset[]
    default_expense_preset?: string
  }) =>
    http.put('/channel-finance/config', payload).then((res) => res.data as ChannelFinanceConfig),
  createEntry: (payload: {
    kind: 'income' | 'expense'
    amount_cents: number
    occurred_on?: string
    reason: string
    handler_name?: string
  }) =>
    http.post('/channel-finance/entries', payload).then((res) => res.data as ChannelFinanceEntry),
  updateEntry: (
    id: number,
    payload: {
      occurred_on?: string
      reason?: string
      handler_name?: string
    },
  ) =>
    http
      .patch(`/channel-finance/entries/${id}`, payload)
      .then((res) => res.data as ChannelFinanceEntry),
  voidEntry: (id: number, note = '') =>
    http
      .post(`/channel-finance/entries/${id}/void`, { note })
      .then((res) => res.data as ChannelFinanceEntry),
  restoreEntry: (id: number) =>
    http
      .post(`/channel-finance/entries/${id}/restore`)
      .then((res) => res.data as ChannelFinanceEntry),
  uploadVoucher: (entryId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http
      .post(`/channel-finance/entries/${entryId}/vouchers`, form)
      .then((res) => res.data as ChannelFinanceVoucher)
  },
  deleteVoucher: (voucherId: number) =>
    http.delete(`/channel-finance/vouchers/${voucherId}`).then((res) => res.data as { ok: boolean }),
  fetchVoucherBlob: (voucherId: number) =>
    http.get(`/channel-finance/vouchers/${voucherId}`, { responseType: 'blob' }).then((res) => res.data as Blob),
}

export const playerWallApi = {
  portalCredential: (playerId: number, reset = false) =>
    http
      .post(`/players/${playerId}/portal-credential`, null, {
        params: reset ? { reset: true } : {},
      })
      .then((res) => res.data as PlayerPortalCredential),
  wall: (q = '') =>
    http
      .get('/player-wall', { params: q ? { q } : {} })
      .then((res) => res.data as PlayerWallPayload),
  comments: (targetPlayerId: number) =>
    http
      .get(`/player-wall/${targetPlayerId}/comments`)
      .then((res) => res.data as PlayerCommentsPayload),
  deleteComment: (commentId: number) =>
    http
      .delete(`/player-wall/comments/${commentId}`)
      .then((res) => res.data as { ok: boolean; deleted_count: number }),
  clearHonorMotto: (targetPlayerId: number) =>
    http
      .delete(`/player-wall/${targetPlayerId}/honor-motto`)
      .then((res) => res.data as { ok: boolean; player_id: number; old_motto: string }),
}

export const checkinApi = {
  overview: (q = '') =>
    http
      .get('/checkin/overview', { params: q ? { q } : {} })
      .then((res) => res.data as CheckinOverviewPayload),
  updateConfig: (payload: {
    enabled?: boolean
    reward_operator_id?: number | null
    milestones?: CheckinMilestone[]
  }) => http.put('/checkin/config', payload).then((res) => res.data as CheckinConfig),
  rewards: (params: { achieved_on?: string; page?: number; page_size?: number } = {}) =>
    http
      .get('/checkin/rewards', { params })
      .then((res) => res.data as Paged<CheckinRewardRow>),
  manualCheckin: (payload: { player_id: number; checked_on?: string; note?: string }) =>
    http.post('/checkin/manual', payload).then(
      (res) =>
        res.data as {
          player_id: number
          game_id: string
          checked_on: string
          note: string
          current_streak: number
          checked_in_today: boolean
          granted_rewards: {
            player_id: number
            game_id: string
            milestone_days: number
            reward_cents: number
            achieved_on: string
            cycle_start_date: string
          }[]
        },
    ),
}

export const honorsApi = {
  overview: (params: {
    period?: HonorPeriod
    date_from?: string
    date_to?: string
    sort?: HonorSort
    tier?: string
    q?: string
  } = {}) =>
    http.get('/honors/overview', { params }).then((res) => res.data as HonorBoardPayload),
  updateConfig: (payload: {
    enabled?: boolean
    public_enabled?: boolean
    score_name?: string
    base_score?: number
    win_delta?: number
    loss_delta?: number
    floor_enabled?: boolean
    min_score?: number
    min_games?: number
    unicorn_min?: number
    top_min?: number
    middle_min?: number
    low_min?: number
    season_start_date?: string
  }) => http.put('/honors/config', payload).then((res) => res.data as HonorConfig),
}

export const lotteryApi = {
  overview: () =>
    http.get('/lottery/overview').then((res) => res.data as LotteryOverviewPayload),
  updateConfig: (payload: {
    enabled?: boolean
    min_games?: number
    max_draws_per_day?: number | null
    reset_hour?: number
    reward_operator_id?: number | null
    show_probability?: boolean
    show_winners?: boolean
  }) => http.put('/lottery/config', payload).then((res) => res.data as LotteryConfig),
  savePrizes: (
    prizes: {
      slot_index: number
      name: string
      prize_type: LotteryPrizeType
      amount_cents: number
      weight: number
      enabled: boolean
      stock_total: number | null
      daily_limit: number | null
      reset_stock_used?: boolean
    }[],
  ) =>
    http
      .put('/lottery/prizes', { prizes })
      .then((res) => res.data as { prizes: LotteryPrizeSlot[] }),
  draws: (params: {
    lottery_day?: string
    status?: string
    prize_type?: string
    q?: string
    page?: number
    page_size?: number
  } = {}) =>
    http.get('/lottery/draws', { params }).then((res) => res.data as Paged<LotteryDrawRow>),
  redeem: (drawId: number, payload: { cost_cents: number; note?: string }) =>
    http
      .post(`/lottery/draws/${drawId}/redeem`, payload)
      .then((res) => res.data as LotteryDrawRow),
  createGrant: (payload: { player_id: number; count: number; note?: string }) =>
    http.post('/lottery/grants', payload).then((res) => res.data as LotteryGrantRow),
  grants: (params: { q?: string; page?: number; page_size?: number } = {}) =>
    http.get('/lottery/grants', { params }).then((res) => res.data as Paged<LotteryGrantRow>),
}
