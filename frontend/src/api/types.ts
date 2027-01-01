export interface Paged<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface UserBrief {
  id: number
  username?: string
  display_name: string
}

export interface AuthUser {
  id: number
  username: string
  display_name: string
  role: 'admin' | 'staff'
  is_admin?: boolean
  is_superadmin?: boolean
  can_edit_ledger_operator?: boolean
  can_pay_salary?: boolean
  merchant_id?: number
  merchant?: { id: number; name: string; login_code?: string }
}

export interface PlatformMerchantRow {
  id: number
  name: string
  login_code: string
  note: string
  status: 'active' | 'disabled'
  user_count: number
  player_count: number
  created_at: string
  updated_at: string
}

export interface ToolItemRow {
  id: number
  content: string
  note: string
  sort_order: number
}

export interface ToolListRow {
  id: number
  name: string
  sort_order: number
  items: ToolItemRow[]
}

export interface ToolListsPayload {
  lists: ToolListRow[]
}

export interface RosterColumn {
  key: string
  label: string
}

export interface RosterEntry {
  id: number
  sort_order: number
  game_id: string
  rank_text: string
  role_text: string
  extra_values: Record<string, string>
  operator?: UserBrief | null
  updated_by?: UserBrief | null
  updated_at: string
}

export interface RosterPayload {
  title: string
  extra_columns: RosterColumn[]
  entries: RosterEntry[]
  has_poster?: boolean
  poster_version?: string
}

export type QueueStatus = 'waiting' | 'playing' | 'done' | 'cancelled'

export interface QueueEntry {
  id: number
  game_id: string
  note: string
  status: QueueStatus
  status_label: string
  wait_minutes: number
  created_at: string
  called_at: string | null
  finished_at: string | null
  operator: UserBrief | null
}

export interface QueuePayload {
  date: string
  shop_name: string
  updated_at: string
  entries: QueueEntry[]
  counts: Record<QueueStatus, number>
}

export interface MerchantPurgeCounts {
  players: number
  players_alive: number
  batches: number
  batches_open: number
  sessions: number
  session_players: number
  ledger: number
  handovers: number
  settlements: number
}

export interface MerchantPurgePreview {
  merchant: { id: number; name: string; status: string }
  counts: MerchantPurgeCounts
  deposit_total_cents: number
  keep: { accounts: boolean; settings: boolean; merchant: boolean }
  warnings: string[]
}

export interface MerchantPurgeResult {
  merchant_id: number
  merchant_name: string
  counts: MerchantPurgeCounts
  backup: string
}

export interface PlayerRow {
  id: number
  game_id: string
  nickname: string
  account: string
  remark: string
  is_blacklisted: boolean
  custom_tea_cents?: number | null
  checkin_enrolled?: boolean
  checkin_enrolled_on?: string | null
  deposit_cents: number
  bonus_cents: number
  balance_cents: number
  deposit_level: 'low' | 'warn' | 'safe'
  games_played: number
  last_active_at: string
  creator: UserBrief | null
  created_at: string
  total_in_cents?: number
  total_out_cents?: number
  bonus_in_cents?: number
  bonus_used_cents?: number
  entry_count?: number
}

export interface PlayerListPayload extends Paged<PlayerRow> {
  deposit_sum_cents: number
}

export interface DeletedPlayerRow extends PlayerRow {
  deleted_at: string
  has_history: boolean
}

export interface PurgePlayerResult {
  id: number
  game_id: string
  mode: 'deleted' | 'archived'
}

export interface PlayerOption {
  id: number
  game_id: string
  account: string
  is_blacklisted: boolean
  custom_tea_cents?: number | null
  checkin_enrolled?: boolean
  checkin_enrolled_on?: string | null
  deposit_cents: number
  bonus_cents: number
  balance_cents: number
}

export interface PlayerImportResult {
  created: number
  deposited_cents: number
}

export interface PlayerImportError {
  row: number
  message: string
}

export interface AiPlayerRef {
  id: number
  game_id: string
  account: string
  deposit_cents: number
  bonus_cents: number
  balance_cents: number
  is_blacklisted: boolean
}

export interface AiCandidate {
  player: AiPlayerRef
  score: number
}

export interface AiPlayerItem {
  raw_name: string
  status: 'matched' | 'ambiguous' | 'unmatched'
  confidence: number | null
  team: number | null
  matched_player: AiPlayerRef | null
  candidates: AiCandidate[]
  is_mvp?: boolean
  is_svp?: boolean
  score_info?: string
  score_num?: number | null
}

export interface AiRecognizePayload {
  items: AiPlayerItem[]
  count: number
  warnings: string[]
  elapsed_ms: number
}

export interface AiStatus {
  enabled: boolean
  model: string
}

export type DividendMode = 'percent' | 'fixed'

export interface LedgerEntryRow {
  id: number
  created_at: string
  reason: string
  reason_label: string
  amount_cents: number
  signed_amount_cents: number
  balance_before_cents: number
  balance_after_cents: number
  bonus_amount_cents: number
  deposit_after_cents: number
  bonus_after_cents: number
  note: string
  player: { id: number; game_id: string }
  counterparty: { id: number; game_id: string } | null
  session: { id: number; name: string } | null
  operator: UserBrief | null
  summary_operator?: UserBrief | null
  transfer_group_id: string | null
  reverses_ledger_id: number | null
  voided?: boolean
}

export interface SessionPlayerRow {
  player_id: number
  game_id: string
  account: string
  tea_fee_cents: number
  side?: 'win' | 'loss' | '' | null
  settle_cents?: number
  balance_before_cents: number
  balance_after_cents: number
}

export interface SessionRow {
  id: number
  name: string
  played_at: string
  mode?: 'normal' | 'settle'
  settle_stake_cents?: number
  skip_tea?: boolean
  has_match_image?: boolean
  match_image_expired?: boolean
  tea_fee_cents: number
  tea_total_cents: number
  has_custom_tea?: boolean
  note: string
  player_count: number
  operator: UserBrief | null
  creator: UserBrief | null
  created_at: string
  players: SessionPlayerRow[]
  tea_free_removed?: string[]
  voided?: boolean
  voided_at?: string | null
  voided_by?: UserBrief | null
  void_note?: string
  voidable?: boolean
  void_block_reason?: 'already_voided' | 'no_permission' | 'salary_paid' | 'player_deleted' | null
  restorable?: boolean
}

export interface SettingsPayload {
  last_tea_cents: number
  deposit_low_cents: number
  deposit_high_cents: number
  dividend_rate_percent?: number
  dividend_mode?: DividendMode
  dividend_fixed_cents?: number
  shop_name: string
  player_portal_enabled?: boolean
  settle_mode_enabled?: boolean
  settle_stake_cents?: number
  website_url?: string
}

export interface SummaryTotals {
  session_count: number
  player_times: number
  tea_cents: number
  add_deposit_cents: number
  refund_cents: number
  cash_diff_cents: number
  dividend_cents: number
}

export type OverviewTodayTotals = Omit<SummaryTotals, 'dividend_cents'> & {
  dividend_cents?: number
}

export interface OperatorSummaryRow extends SummaryTotals {
  user: UserBrief | null
  dividend_rate_percent?: number
  dividend_rate_custom?: boolean
  salary_pay_method?: SalaryPayMethod
}

export interface OperatorSummary {
  date_from: string
  date_to: string
  dividend_mode?: DividendMode
  dividend_rate_percent?: number
  dividend_fixed_cents?: number
  rows: OperatorSummaryRow[]
  totals: SummaryTotals
}

export type SalaryPayMethod = 'deposit' | 'wechat'

export interface SalaryPreviewItem {
  user_id: number
  display_name: string
  amount_cents: number
  salary_pay_method: SalaryPayMethod
  salary_player_id: number | null
  salary_player_game_id: string | null
  paid: boolean
  paid_amount_cents: number
  paid_batch_id: string | null
  paid_method?: SalaryPayMethod | null
}

export interface SalaryPreview {
  wage_date: string
  start_text: string
  end_text: string
  items: SalaryPreviewItem[]
  total_cents: number
}

export interface SalaryHandoverEvent {
  time: string
  operator_name: string
  reason_label: string
  is_after: boolean
  shift_tag: string
}

export interface SalaryHandoverInfo {
  detected: boolean
  mode: 'handover_gap' | 'overlap_night_end' | 'default_in_gap' | 'no_morning' | 'fallback' | 'already_past'
  summary: string
  night_operator: string | null
  night_end: string | null
  morning_operator: string | null
  morning_start: string | null
  overlap: boolean
  alt_end: string | null
  alt_label: string | null
  events: SalaryHandoverEvent[]
}

export interface SalaryNextWindow {
  start: string
  end: string
  source: 'last_paid' | 'default'
  anchor_end: string | null
  handover?: SalaryHandoverInfo
}

export interface SinceLastPayWindow {
  start: string
  end: string
  source: 'last_paid' | 'default'
  anchor_end: string | null
}

export interface SalaryPayResult {
  batch_id: string
  wage_date: string
  lines: {
    user_id: number
    display_name: string
    pay_method?: SalaryPayMethod
    player_id: number | null
    amount_cents: number
    ledger_entry_id: number | null
  }[]
  total_cents: number
  deposit_total_cents?: number
  wechat_total_cents?: number
}

export interface SalaryRecordLine {
  id: number
  user: UserBrief | null
  pay_method?: SalaryPayMethod
  player: { id: number; game_id: string } | null
  amount_cents: number
  ledger_entry_id: number | null
}

export interface SalaryRecordBatch {
  batch_id: string
  wage_date: string
  period_start: string
  period_end: string
  created_at: string
  note: string
  status: 'live' | 'voided'
  total_cents: number
  people_count: number
  paid_by: UserBrief | null
  voided_at: string | null
  voided_by: UserBrief | null
  lines: SalaryRecordLine[]
}

export interface SalaryRecordsSummary {
  live_total_cents: number
  live_batch_count: number
  live_payment_count: number
  voided_total_cents: number
  voided_payment_count: number
}

export interface SalaryRecordsPayload extends Paged<SalaryRecordBatch> {
  summary: SalaryRecordsSummary
}

export interface SalaryQuickBootstrap {
  shop_name: string
  operator_name: string
  window: SalaryNextWindow
  summary: OperatorSummary
  preview: SalaryPreview
}

export interface OperatorOption {
  id: number
  username: string
  display_name: string
  role: 'admin' | 'staff'
  is_active: boolean
}

export interface OperatorCashSummary {
  operator: UserBrief | null
  add_deposit_cents: number
  refund_cents: number
  cash_diff_cents: number
  entry_count: number
}

export interface OverviewPayload {
  date: string
  total_deposit_cents: number
  positive_deposit_cents?: number
  negative_deposit_cents?: number
  negative_player_count?: number
  total_bonus_cents: number
  player_count: number
  low_deposit_count: number
  deposit_low_cents: number
  deposit_high_cents: number
  dividend_mode?: DividendMode
  dividend_rate_percent?: number
  dividend_fixed_cents?: number
  website_url?: string
  settle_mode_enabled?: boolean
  today: OverviewTodayTotals
  today_operators: OperatorSummaryRow[]
  recent_records: LedgerEntryRow[]
}

export interface AccountRow {
  id: number
  username: string
  display_name: string
  role: 'admin' | 'staff'
  is_active: boolean
  is_superadmin?: boolean
  can_edit_ledger_operator?: boolean
  can_pay_salary?: boolean
  hide_in_dashboard?: boolean
  dividend_rate_percent?: number | null
  merchant_id?: number
  last_login_at: string | null
  created_at: string
}

export interface PreviewPayload {
  items: {
    player_id: number
    game_id: string
    account: string
    before_cents: number
    deduct_cents: number
    custom_tea?: boolean
    after_cents: number
    deposit_before_cents: number
    deposit_after_cents: number
    bonus_before_cents: number
    bonus_after_cents: number
    bonus_deduct_cents: number
    level: string
    negative: boolean
  }[]
  count: number
  tea_fee_cents: number
  tea_total_cents: number
  negative_count: number
  negative_players: string[]
  tea_free_removed: string[]
}

export interface RechargeCampaign {
  id: number
  threshold_cents: number
  bonus_cents: number
  created_at: string
  updated_at: string
}

export interface ReconcilePayload {
  ok: boolean
  checked: number
  total_deposit_cents: number
  total_bonus_cents: number
  total_ledger_cents: number
  total_cash_ledger_cents: number
  total_bonus_ledger_cents: number
  problems: {
    player_id: number
    game_id: string
    stored_cents: number
    ledger_sum_cents: number
    last_balance_cents: number
    stored_bonus_cents: number
    ledger_bonus_sum_cents: number
    last_bonus_cents: number
  }[]
}

// ---------------- 频道收支（仅管理员） ----------------

export interface ChannelFinanceVoucher {
  id: number
  entry_id: number
  file_name: string
  mime_type: string
  size_bytes: number
  created_at: string
}

export interface ChannelFinanceExpensePreset {
  label: string
  default_amount_cents: number | null
}

export interface ChannelFinanceConfig {
  opening_balance_cents: number
  opening_note: string
  expense_presets: ChannelFinanceExpensePreset[]
  default_expense_preset: string
  updated_by: UserBrief | null
  updated_at: string | null
}

export interface ChannelFinanceBalance {
  opening_balance_cents: number
  all_income_cents: number
  all_expense_cents: number
  current_balance_cents: number
}

export interface ChannelFinancePeriodSummary {
  income_cents: number
  expense_cents: number
  net_cents: number
  live_count: number
  voided_count: number
}

export interface ChannelFinanceEntry {
  id: number
  kind: 'income' | 'expense'
  source: 'salary' | 'manual'
  amount_cents: number
  occurred_on: string
  reason: string
  handler_name: string
  recorder: UserBrief | null
  salary_wage_date: string | null
  salary_period_start: string
  salary_period_end: string
  salary_tea_cents: number
  salary_dividend_cents: number
  created_at: string
  updated_at: string
  voided: boolean
  voided_at: string | null
  voided_by: UserBrief | null
  void_note: string
  editable: boolean
  voidable: boolean
  restorable: boolean
  balance_before_cents?: number | null
  balance_after_cents?: number | null
  vouchers: ChannelFinanceVoucher[]
}

export interface ChannelFinanceListPayload extends Paged<ChannelFinanceEntry> {
  config: ChannelFinanceConfig
  balance: ChannelFinanceBalance
  period_summary: ChannelFinancePeriodSummary
}

// ---------------- 玩家端（我的账单 + 全员 ID 评论墙） ----------------

export interface PlayerPortalProfile {
  id: number
  game_id: string
  merchant_id: number
  merchant_name: string
  deposit_cents: number
  bonus_cents: number
  total_balance_cents: number
  games_played: number
  honor_motto?: string
}

export interface PlayerPortalLoginResult {
  access_token: string
  expires_in: number
  player: PlayerPortalProfile
}

export interface PlayerPortalCredential {
  player_id: number
  game_id: string
  portal_token: string
  portal_code: string
  portal_path: string
  portal_enabled: boolean
}

export interface PlayerPortalLedgerItem {
  id: number
  reason: string
  amount_cents: number
  bonus_amount_cents: number
  balance_before_cents: number
  balance_after_cents: number
  deposit_after_cents: number
  bonus_after_cents: number
  session_id?: number | null
  session_name: string
  has_match_image?: boolean
  match_image_expired?: boolean
  counterparty_game_id: string
  operator_name: string
  note: string
  created_at: string
}

export interface PlayerWallItem {
  id: number
  game_id: string
  comment_count: number
}

export interface PlayerWallPayload {
  items: PlayerWallItem[]
  max_comment_count: number
  total_players: number
  total_comments: number
}

export interface PlayerCommentItem {
  id: number
  target_player_id: number
  parent_id: number | null
  content: string
  is_anonymous: boolean
  author_player_id: number | null
  author_name: string
  real_author_game_id: string | null
  reply_to_name: string | null
  like_count: number
  liked: boolean
  can_delete: boolean
  created_at: string
  replies?: PlayerCommentItem[]
}

export interface PlayerCommentsPayload {
  target: { id: number; game_id: string; honor_motto?: string }
  total_count: number
  items: PlayerCommentItem[]
}

// ---------------- 频道签到活动（v25） ----------------

export interface CheckinMilestone {
  days: number
  reward_cents: number
}

export interface CheckinNextMilestone {
  days: number
  reward_cents: number
  remaining_days: number
}

export interface CheckinConfig {
  enabled: boolean
  start_date: string
  reward_operator_id: number | null
  reward_operator: UserBrief | null
  milestones: CheckinMilestone[]
  cycle_days: number
  updated_by: UserBrief | null
  updated_at: string | null
}

export interface CheckinOperatorOption {
  id: number
  username: string
  display_name: string
  role: 'admin' | 'staff'
  can_pay_salary: boolean
}

export interface CheckinLeaderboardRow {
  player_id: number
  game_id: string
  enrolled_on: string
  current_streak: number
  cycle_days: number
  cycle_start_date: string | null
  checked_in_today: boolean
  cycle_completed_today: boolean
  last_checkin_date: string | null
  total_checkin_days: number
  next_milestone: CheckinNextMilestone | null
}

export interface CheckinOverviewPayload {
  config: CheckinConfig
  operators: CheckinOperatorOption[]
  stats: {
    enrolled_count: number
    today_checked_in_count: number
    active_streak_count: number
    total_reward_count: number
    total_reward_cents: number
  }
  leaderboard: CheckinLeaderboardRow[]
  today_rewards: CheckinRewardRow[]
}

export interface CheckinRewardRow {
  id: number
  player_id: number
  game_id: string
  cycle_start_date: string
  milestone_days: number
  reward_cents: number
  achieved_on: string
  trigger_session_id: number | null
  ledger_entry_id: number | null
  channel_entry_id: number | null
  operator: UserBrief | null
  created_at: string
}

export interface PlayerCheckinReward {
  id: number
  milestone_days: number
  reward_cents: number
  achieved_on: string
  cycle_start_date: string
  created_at: string
}

export interface PlayerCheckinStatus {
  enabled: boolean
  enrolled?: boolean
  enrolled_on?: string
  start_date?: string
  milestones?: CheckinMilestone[]
  current_streak?: number
  cycle_days?: number
  cycle_start_date?: string | null
  checked_in_today?: boolean
  cycle_completed_today?: boolean
  last_checkin_date?: string | null
  total_checkin_days?: number
  next_milestone?: CheckinNextMilestone | null
  rewards?: PlayerCheckinReward[]
}

// ---------------- 记账清包模式与工作台（v27） ----------------

export interface WorkbenchPlayer {
  id: number
  game_id: string
  account: string
  deposit_cents: number
  bonus_cents: number
  balance_cents: number
  custom_tea_cents: number | null
  tea_free: boolean
  effective_tea_cents: number
}

export interface WorkbenchTable {
  id: number
  name: string
  sort_order: number
  player_ids: number[]
  players: WorkbenchPlayer[]
  updated_at: string
}

export interface SettlePreviewItem {
  player_id: number
  game_id: string
  account: string
  side: 'win' | 'loss' | 'tea_only'
  tea_fee_cents: number
  custom_tea: boolean
  tea_free: boolean
  settle_cents: number
  net_cents: number
  bonus_deduct_cents: number
  before_cents: number
  after_cents: number
  deposit_before_cents: number
  deposit_after_cents: number
  bonus_before_cents: number
  bonus_after_cents: number
  level: 'low' | 'warn' | 'safe'
  negative: boolean
}

export interface SettlePreviewPayload {
  stake_cents: number
  tea_fee_cents: number
  skip_tea?: boolean
  winners: SettlePreviewItem[]
  losers: SettlePreviewItem[]
  tea_only: SettlePreviewItem[]
  tea_total_cents: number
  bonus_deduct_total_cents: number
  negative_count: number
  negative_players: string[]
  recent_duplicate: boolean
  duplicate_session_name: string | null
  external_game_duplicate?: boolean
  external_game_duplicate_name?: string | null
}

export interface AiMatchRecognizePayload {
  model: string
  winners: AiPlayerItem[]
  losers: AiPlayerItem[]
  warnings: string[]
  elapsed_ms: number
}

export interface MatchLookupArea {
  id: number
  name: string
}

export interface MatchLookupStatus {
  enabled: boolean
  default_area_id: number
  areas: MatchLookupArea[]
}

export interface MatchLookupItem {
  game_id: string
  is_custom: boolean
  is_remake: boolean
  supports_detail: boolean
  result: 'win' | 'loss' | null
  mode_label: string
  raw_mode_text: string
  time_text: string
  duration_text: string
  role: string
  role_label: string
  end_type: string
  champion_id: string
  champion_icon: string
  score: number | null
  kills: number | null
  deaths: number | null
  assists: number | null
  raw_text: string
  settled: boolean
  settled_session_name: string | null
}

export interface MatchLookupListPayload {
  status: 'ok' | 'not_found_or_private' | string
  nickname: string
  open_id: string
  area_id: number
  area_name: string
  message: string
  cached: boolean
  profile: {
    name?: string
    areaId?: number
    areaName?: string
    level?: number | null
    iconUrl?: string
    publicInfo?: string
  } | null
  matches: MatchLookupItem[]
}

export interface MatchLookupDetailPayload {
  game_id: string
  area_id: number
  area_name: string
  game_mode: string
  already_settled: boolean
  settled_session_name: string | null
  winners: AiPlayerItem[]
  losers: AiPlayerItem[]
  warnings: string[]
  elapsed_ms: number
}

// ---------------- 段位位置维护统计（v28） ----------------

export interface AccountMaintenanceRow {
  user: UserBrief & { role?: 'admin' | 'staff' }
  total_count: number
  period_count: number
  last_updated_at: string | null
}

export interface AccountMaintenanceSummary {
  date_from: string
  date_to: string
  total_players: number
  filled_count: number
  missing_count: number
  period_filled_count: number
  rows: AccountMaintenanceRow[]
}

// ---------------- 玩家自定义快捷筛选分组（v38） ----------------

export interface PlayerGroupMember {
  id: number
  game_id: string
  account: string
}

export interface PlayerGroup {
  id: number
  name: string
  sort_order: number
  player_ids: number[]
  players: PlayerGroupMember[]
  count: number
  created_at: string
  updated_at: string
}

// ---------------- 荣誉榜（v40） ----------------

export type HonorTierKey = 'unicorn' | 'top' | 'middle' | 'low' | 'niuma' | 'unranked'
export type HonorPeriod = 'season' | 'all' | 'month' | 'week' | '30d' | 'custom'
export type HonorSort = 'score' | 'net_wins' | 'win_rate'

export interface HonorTierMeta {
  key: HonorTierKey
  label: string
  icon: string
  color: string
  min_score: number | null
  max_score: number | null
  range_text: string
}

export interface HonorConfig {
  enabled: boolean
  public_enabled: boolean
  score_name: string
  score_name_custom?: string
  base_score: number
  win_delta: number
  loss_delta: number
  floor_enabled: boolean
  min_score: number
  min_games: number
  unicorn_min?: number
  top_min?: number
  middle_min?: number
  low_min?: number
  season_start_date: string
  updated_by?: UserBrief | null
  updated_at?: string | null
}

export type HonorReactionType = 'worship' | 'challenge' | 'cheer'

export interface HonorTitleBadge {
  key: string
  label: string
  icon: string
  color: string
  desc: string
}

export interface HonorTitleLeader extends HonorTitleBadge {
  player_id?: number
  game_id: string
  tier_icon: string
  score: number
}

export interface HonorHighlight {
  kind: 'win_streak' | 'streak_break' | 'tier_up' | 'loss_streak' | string
  icon: string
  text: string
  session_name: string
  played_at: string
  player_id?: number
  game_id: string
}

export interface HonorTopComment {
  content: string
  author_name: string
  is_anonymous: boolean
  like_count: number
}

export interface HonorReactions {
  worship: number
  challenge: number
  cheer: number
}

export interface HonorRelationItem {
  player_id: number
  game_id: string
  games: number
  wins: number
  losses: number
  win_rate: number
}

export interface HonorProfilePayload {
  player_id: number
  game_id: string
  honor_motto: string
  score_name: string
  period: HonorPeriod
  period_label: string
  entry: HonorRow | null
  comment_count: number
  top_comment: HonorTopComment | null
  reactions: HonorReactions
  my_reactions: HonorReactionType[]
  recent_reactors: Record<HonorReactionType, string[]>
  relations: {
    best_partner: HonorRelationItem | null
    worst_partner: HonorRelationItem | null
    nemesis: HonorRelationItem | null
    prey: HonorRelationItem | null
  }
}

export interface HonorRow {
  rank: number | null
  player_id?: number
  game_id: string
  honor_motto?: string
  score: number
  recent_7d_delta?: number
  wins: number
  losses: number
  games: number
  net_wins: number
  win_rate: number
  is_ranked: boolean
  min_games: number
  tier: HonorTierKey
  tier_label: string
  tier_icon: string
  tier_color: string
  provisional_tier: Exclude<HonorTierKey, 'unranked'>
  provisional_tier_label: string
  provisional_tier_icon: string
  current_streak: number
  max_win_streak: number
  last_played_at: string
  titles?: HonorTitleBadge[]
  comment_count?: number
  top_comment?: HonorTopComment | null
  reactions?: HonorReactions
  my_reactions?: HonorReactionType[]
}

export interface HonorBoardPayload {
  enabled?: boolean
  public_enabled?: boolean
  merchant_name: string
  score_name?: string
  config: HonorConfig
  period?: HonorPeriod
  period_label?: string
  date_from?: string | null
  date_to?: string | null
  sort?: HonorSort
  total_sessions: number
  total_ranked: number
  total_unranked: number
  total_players: number
  tier_counts: Record<HonorTierKey, number>
  tiers: HonorTierMeta[]
  title_leaders?: HonorTitleLeader[]
  highlights?: HonorHighlight[]
  items: HonorRow[]
  unranked_items: HonorRow[]
}

export interface PlayerHonorStatus {
  enabled: boolean
  merchant_name: string
  score_name: string
  period?: HonorPeriod
  period_label?: string
  has_record: boolean
  entry: HonorRow | null
  total_ranked: number
  min_games: number
  base_score?: number
  win_delta?: number
  loss_delta?: number
  season_start_date: string
}

// ---------------- 玩家端幸运抽奖（v46） ----------------

export type LotteryPrizeType = 'empty' | 'deposit' | 'custom'
export type LotteryDrawStatus = 'fulfilled' | 'pending' | 'redeemed'

export interface LotteryConfig {
  enabled: boolean
  min_games: number
  max_draws_per_day: number | null
  reset_hour: number
  reward_operator_id: number | null
  reward_operator: UserBrief | null
  show_probability: boolean
  show_winners: boolean
  updated_by?: UserBrief | null
  updated_at?: string
}

export interface LotteryPrizeSlot {
  id: number | null
  slot_index: number
  name: string
  prize_type: LotteryPrizeType
  amount_cents: number
  weight: number
  enabled: boolean
  active: boolean
  stock_total: number | null
  stock_used: number
  daily_limit: number | null
  daily_used: number
  total_remaining: number | null
  daily_remaining: number | null
  remaining: number | null
  is_sold_out: boolean
  probability_percent: number
  updated_at: string
}

export interface LotteryDrawRow {
  id: number
  player_id?: number
  game_id?: string
  lottery_day: string
  draw_seq?: number
  source?: 'game' | 'grant'
  games_count: number
  prize_id?: number | null
  slot_index: number
  prize_name: string
  prize_type: LotteryPrizeType
  amount_cents: number
  cost_cents?: number
  status: LotteryDrawStatus
  ledger_entry_id?: number | null
  channel_entry_id?: number | null
  operator?: UserBrief | null
  redeemed_at: string | null
  redeemed_by?: UserBrief | null
  redeem_note: string
  created_at: string
}

export interface LotteryGrantRow {
  id: number
  player_id: number
  game_id: string
  count: number
  used_count: number
  remaining_count: number
  note: string
  operator: UserBrief | null
  created_at: string
}

export interface LotteryOverviewPayload {
  config: LotteryConfig
  today_day: string
  pool_exhausted: boolean
  operators: UserBrief[]
  prizes: LotteryPrizeSlot[]
  stats: {
    today_draws: number
    today_wins: number
    today_players: number
    total_draws: number
    pending_count: number
    total_deposit_cents: number
    total_cost_cents: number
    bonus_draws_remaining_total?: number
  }
}

export interface PlayerLotterySlot {
  slot_index: number
  name: string
  prize_type: LotteryPrizeType
  amount_cents: number
  enabled: boolean
  is_sold_out: boolean
  probability_percent?: number
  remaining?: number | null
}

export interface PlayerLotteryWinner {
  id: number
  game_id: string
  prize_name: string
  prize_type: LotteryPrizeType
  amount_cents: number
  lottery_day: string
  created_at: string
}

export interface PlayerLotteryStatus {
  enabled: boolean
  min_games?: number
  max_draws_per_day?: number | null
  reset_hour?: number
  reset_hint?: string
  lottery_day?: string
  show_probability?: boolean
  show_winners?: boolean
  games_today?: number
  today_draws_count?: number
  game_drawn_today?: number
  game_remaining_draws?: number
  bonus_draws_remaining?: number
  total_chances_today?: number
  remaining_draws?: number
  daily_cap_reached?: boolean
  remaining_games?: number
  has_drawn_today?: boolean
  pool_exhausted?: boolean
  can_draw?: boolean
  today_draw?: LotteryDrawRow | null
  slots?: PlayerLotterySlot[]
  recent_winners?: PlayerLotteryWinner[]
  my_draws?: LotteryDrawRow[]
}

export interface PlayerLotteryDrawResult {
  draw: LotteryDrawRow
  deposit_cents: number
  bonus_cents: number
  total_balance_cents: number
  status: PlayerLotteryStatus
}
