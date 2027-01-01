<template>
  <div v-loading="loading && loaded" element-loading-text="正在刷新…" class="page dashboard-view">
    <div class="page-head">
      <span class="page-title">经营看板</span>
      <span class="page-sub">今日全店概况 · 时段操作人对账与发薪</span>
      <div class="spacer"></div>
      <el-button size="small" :icon="Refresh" :loading="loading" @click="loadAll">刷新全部</el-button>
    </div>

    <!-- 第一部分：今日实时经营大盘 -->
    <section v-if="overview" class="today-board">
      <div class="kpi-grid">
        <div
          class="kpi-card"
          :class="(overview.today.cash_diff_cents || 0) < 0 ? 'accent-danger' : 'accent-success'"
        >
          <span class="kpi-label">今日现金差额</span>
          <b
            class="kpi-val"
            :class="(overview.today.cash_diff_cents || 0) < 0 ? 'diff-out' : 'diff-in'"
          >
            ¥{{ formatCents(overview.today.cash_diff_cents || 0) }}
          </b>
          <small class="kpi-sub">
            {{ (overview.today.cash_diff_cents || 0) < 0 ? '店长应补' : '店员应交' }} · 收 ¥{{
              formatCents(overview.today.add_deposit_cents)
            }}
            / 退 ¥{{ formatCents(overview.today.refund_cents) }}
          </small>
        </div>

        <div class="kpi-card accent-primary">
          <span class="kpi-label">今日茶水收入</span>
          <b class="kpi-val">¥{{ formatCents(overview.today.tea_cents || 0) }}</b>
          <small class="kpi-sub">今日已开 {{ overview.today.session_count || 0 }} 局</small>
        </div>

        <div class="kpi-card accent-neutral">
          <span class="kpi-label">在库净押金</span>
          <b class="kpi-val">¥{{ formatCents(overview.total_deposit_cents || 0) }}</b>
          <small class="kpi-sub kpi-breakdown">
            <span>正余额 ¥{{ formatCents(overview.positive_deposit_cents ?? 0) }}</span>
            <span>·</span>
            <button type="button" class="kpi-neg-link" @click="goNegativePlayers">
              欠费 ¥{{ formatCents(overview.negative_deposit_cents ?? 0) }}（{{ overview.negative_player_count ?? 0 }}人）
            </button>
            <template v-if="(overview.total_bonus_cents || 0) > 0">
              <span>·</span>
              <span>赠金 ¥{{ formatCents(overview.total_bonus_cents) }}</span>
            </template>
          </small>
        </div>

        <div
          class="kpi-card clickable"
          :class="(overview.low_deposit_count || 0) > 0 ? 'alert accent-warn' : 'accent-neutral'"
          @click="goLowDepositPlayers"
        >
          <span class="kpi-label">押金不足预警</span>
          <b class="kpi-val" :class="{ 'diff-out': (overview.low_deposit_count || 0) > 0 }">
            {{ overview.low_deposit_count || 0 }} 人
          </b>
          <small class="kpi-sub">
            低于 ¥{{ formatCents(overview.deposit_low_cents || 3000) }}，点此直达玩家库催补 →
          </small>
        </div>
      </div>
    </section>

    <!-- 第二部分：按时段操作人汇总与工资结算 -->
    <div v-if="error" class="panel state-panel">
      <div class="state-title">汇总数据暂不可用</div>
      <div class="state-desc muted">操作人汇总没有加载成功，请检查网络或服务后重试。</div>
      <el-button type="primary" :loading="loading" @click="loadAll">重试</el-button>
    </div>

    <div
      v-else-if="!loaded"
      v-loading="true"
      element-loading-text="正在加载看板数据…"
      class="panel state-panel state-loading"
    >
      <div class="state-title">正在加载看板数据…</div>
    </div>

    <template v-else>
      <section class="panel summary-section">
        <div class="sum-head">
          <div class="sh-left">
            <span class="section-title">{{ auth.isAdmin ? '时段操作人汇总' : '我的时段汇总' }}</span>
            <el-tooltip
              v-if="auth.isAdmin"
              content="仅管理员可见（全员汇总与个人分红比例）"
              placement="top"
            >
              <el-icon class="admin-lock-icon"><Lock /></el-icon>
            </el-tooltip>
            <span v-if="auth.isAdmin" class="rule-pill">
              {{
                data.dividend_mode === 'fixed'
                  ? `全店默认：每局固定 ¥${formatCents(data.dividend_fixed_cents ?? 0)}`
                  : `全店默认：茶水比例 ${data.dividend_rate_percent ?? 0}%`
              }}
            </span>
          </div>

          <div class="sh-actions">
            <el-date-picker
              v-model="range"
              type="datetimerange"
              value-format="YYYY-MM-DDTHH:mm:ss"
              format="MM-DD HH:mm:ss"
              range-separator="至"
              start-placeholder="开始时间"
              end-placeholder="结束时间"
              :clearable="false"
              :shortcuts="shortcuts"
              :style="{ width: '326px' }"
              @change="onManualRangeChange"
            />
            <el-button
              v-if="!auth.isAdmin"
              size="small"
              :loading="sinceLastPayLoading"
              @click="viewSinceLastPay"
            >
              看一下上次发薪时间到现在我的汇总
            </el-button>
            <el-button v-else size="small" @click="applyRangeUntilNow">
              截止现在
            </el-button>
            <el-button v-if="auth.canPaySalary" size="small" @click="continueFromLastPay">
              续接上次发薪
            </el-button>
            <el-button v-if="auth.canPaySalary" size="small" @click="generateReport">
              复制工资单
            </el-button>
            <el-button v-if="auth.canPaySalary" size="small" @click="copyChannelIncome">
              复制频道收入
            </el-button>
            <el-button v-if="auth.canPaySalary" size="small" type="primary" @click="payVisible = true">
              发工资
            </el-button>
            <el-button v-if="auth.canPaySalary" size="small" @click="openQuickLinkDialog">
              快捷链接
            </el-button>
          </div>
        </div>

        <div v-if="auth.canPaySalary && handover && handover.summary" class="handover-box">
          <div class="handover-bar">
            <span class="handover-dot" :class="handover.overlap ? 'warn' : 'ok'"></span>
            <span class="handover-text">{{ handover.summary }}</span>
            <div class="spacer"></div>
            <el-button
              v-if="handover.overlap && handover.alt_end && handover.alt_label"
              link
              type="warning"
              size="small"
              @click="applyAltEnd"
            >
              {{ handover.alt_label }}
            </el-button>
            <el-button
              v-if="handover.events && handover.events.length"
              link
              type="primary"
              size="small"
              @click="handoverEventsVisible = !handoverEventsVisible"
            >
              {{ handoverEventsVisible ? '收起交接流水' : '查看交接流水' }}
            </el-button>
          </div>
          <div v-if="handoverEventsVisible && handover.events?.length" class="handover-events">
            <template v-for="(ev, idx) in handover.events" :key="`${ev.time}-${idx}`">
              <div
                v-if="idx === firstAfterHandoverIdx"
                class="handover-cut-line"
              >
                <span>统计截止于 {{ range[1]?.slice(11, 19) || '08:00:00' }}（以下计入次日）</span>
              </div>
              <div class="he-row" :class="{ after: ev.is_after }">
                <span class="he-time mono">{{ ev.time }}</span>
                <span class="he-op">{{ ev.operator_name }}</span>
                <span v-if="ev.shift_tag" class="he-shift" :class="ev.shift_tag === '夜班' ? 'night' : 'morning'">
                  {{ ev.shift_tag }}
                </span>
                <span class="he-reason muted">{{ ev.reason_label }}</span>
              </div>
            </template>
            <div
              v-if="firstAfterHandoverIdx === -1"
              class="handover-cut-line"
            >
              <span>统计截止于 {{ range[1]?.slice(11, 19) || '08:00:00' }}（此后暂无新流水）</span>
            </div>
          </div>
        </div>

        <!-- 区间合计条 -->
        <div class="period-strip">
          <div class="ps-item">
            <span>区间场次</span><b>{{ data.totals.session_count }}</b>
          </div>
          <div class="ps-item">
            <span>茶水合计</span><b>¥{{ formatCents(data.totals.tea_cents) }}</b>
          </div>
          <div class="ps-item">
            <span>收押金</span><b>¥{{ formatCents(data.totals.add_deposit_cents) }}</b>
          </div>
          <div class="ps-item">
            <span>退押金</span><b>¥{{ formatCents(data.totals.refund_cents) }}</b>
          </div>
          <div class="ps-item">
            <span>现金差额</span>
            <b :class="data.totals.cash_diff_cents < 0 ? 'diff-out' : 'diff-in'">
              ¥{{ formatCents(data.totals.cash_diff_cents) }}
            </b>
          </div>
          <div class="ps-item">
            <span>{{ auth.isAdmin ? '分红合计' : '我的分红' }}</span>
            <b class="div">¥{{ formatCents(data.totals.dividend_cents) }}</b>
          </div>
        </div>

        <el-table
          v-if="displayRows.length"
          :data="displayRows"
          :show-summary="auth.isAdmin"
          :summary-method="summaryMethod"
          class="desktop-only"
          style="width: 100%"
        >
          <el-table-column label="操作人" min-width="150">
            <template #default="{ row }">
              <div class="cell-main">{{ row.user?.display_name || '未知' }}</div>
              <div class="cell-sub">{{ row.user?.username || '-' }}</div>
            </template>
          </el-table-column>
          <el-table-column label="场次" width="84" align="right">
            <template #default="{ row }"><b class="mono">{{ row.session_count }}</b></template>
          </el-table-column>
          <el-table-column label="人次" width="84" align="right">
            <template #default="{ row }"><span class="mono">{{ row.player_times }}</span></template>
          </el-table-column>
          <el-table-column label="茶水" width="118" align="right">
            <template #default="{ row }"><span class="mono">¥{{ formatCents(row.tea_cents) }}</span></template>
          </el-table-column>
          <el-table-column label="收押金" width="118" align="right">
            <template #default="{ row }"><span class="mono">¥{{ formatCents(row.add_deposit_cents) }}</span></template>
          </el-table-column>
          <el-table-column label="退押金" width="118" align="right">
            <template #default="{ row }"><span class="mono">¥{{ formatCents(row.refund_cents) }}</span></template>
          </el-table-column>
          <el-table-column label="现金差额（正=应交 / 负=应补）" width="170" align="right">
            <template #default="{ row }">
              <span :class="row.cash_diff_cents < 0 ? 'diff-out' : 'diff-in'">
                ¥{{ formatCents(row.cash_diff_cents) }}
              </span>
              <div class="cell-sub">
                {{ row.cash_diff_cents < 0 ? '店长应补' : '店员应交' }}
              </div>
            </template>
          </el-table-column>
          <el-table-column label="分红" width="132" align="right">
            <template #default="{ row }">
              <b class="div mono">¥{{ formatCents(row.dividend_cents) }}</b>
              <div v-if="auth.isAdmin" class="cell-sub" :class="{ 'rate-custom': row.dividend_rate_custom }">
                {{ rowRateLabel(row) }}
              </div>
            </template>
          </el-table-column>
        </el-table>

        <div v-if="displayRows.length" class="mobile-only summary-cards">
          <div v-for="row in displayRows" :key="row.user?.id || 'x'" class="summary-card">
            <div class="sc-head">
              <div class="cell-main">{{ row.user?.display_name || '未知' }}</div>
              <span :class="row.cash_diff_cents < 0 ? 'diff-out' : 'diff-in'">
                {{ row.cash_diff_cents < 0 ? '应补' : '应交' }}
                ¥{{ formatCents(Math.abs(row.cash_diff_cents)) }}
              </span>
            </div>
            <div class="sc-grid">
              <div><span>场次</span><b>{{ row.session_count }}</b></div>
              <div><span>茶水</span><b>¥{{ formatCents(row.tea_cents) }}</b></div>
              <div><span>收押金</span><b>¥{{ formatCents(row.add_deposit_cents) }}</b></div>
              <div><span>退押金</span><b>¥{{ formatCents(row.refund_cents) }}</b></div>
              <div>
                <span>{{ auth.isAdmin ? `分红（${rowRateLabel(row)}）` : '分红' }}</span>
                <b class="div">¥{{ formatCents(row.dividend_cents) }}</b>
              </div>
            </div>
          </div>
        </div>

        <el-empty v-if="!displayRows.length" description="所选时间区间暂无记录" :image-size="76" />

        <div v-if="reportVisible" class="report-box">
          <el-input v-model="reportText" type="textarea" :rows="reportRows" readonly resize="none" />
          <div class="income-preview-row">
            <span class="muted small">记账群频道收入：</span>
            <b class="mono">{{ channelIncomeText }}</b>
          </div>
          <div class="report-actions">
            <el-button size="small" type="primary" @click="copyReport">再次复制工资单</el-button>
            <el-button size="small" @click="copyChannelIncome">复制频道收入</el-button>
            <el-button size="small" @click="reportVisible = false">收起</el-button>
          </div>
        </div>
      </section>

      <!-- 段位位置维护统计 -->
      <section v-if="accountMaint" class="panel maint-section">
        <div class="maint-head">
          <div class="sh-left">
            <span class="section-title">玩家段位位置维护统计</span>
            <el-tooltip
              v-if="auth.isAdmin"
              content="仅管理员可见全员维护排行"
              placement="top"
            >
              <el-icon class="admin-lock-icon"><Lock /></el-icon>
            </el-tooltip>
            <span class="rule-pill">
              已维护 {{ accountMaint.filled_count }} / {{ accountMaint.total_players }} 人（{{
                maintPercent
              }}%）· 待补 {{ accountMaint.missing_count }} 人
            </span>
          </div>
          <div class="maint-actions">
            <span v-if="accountMaint.period_filled_count > 0" class="muted small">
              当前时段新维护 <b>+{{ accountMaint.period_filled_count }}</b>
            </span>
            <el-button
              v-if="accountMaint.missing_count > 0"
              size="small"
              type="warning"
              plain
              @click="goMissingAccountPlayers"
            >
              去补齐未填玩家 →
            </el-button>
          </div>
        </div>

        <el-progress
          :percentage="maintPercent"
          :stroke-width="6"
          :show-text="false"
          class="maint-progress"
        />

        <div v-if="accountMaint.rows.length" class="maint-grid">
          <div v-for="item in accountMaint.rows" :key="item.user.id" class="maint-card">
            <div class="mc-row-top">
              <div class="mc-user">
                <b>{{ item.user.display_name }}</b>
                <el-tag
                  size="small"
                  :type="item.user.role === 'admin' ? 'primary' : 'info'"
                  effect="plain"
                >
                  {{ item.user.role === 'admin' ? '管理员' : '店员' }}
                </el-tag>
              </div>
              <span v-if="item.period_count > 0" class="mc-period">
                本时段 +{{ item.period_count }}
              </span>
            </div>
            <div class="mc-row-bottom">
              <span class="mc-total">
                累计维护 <b>{{ item.total_count }}</b> 人
              </span>
              <span class="muted small">
                {{ item.last_updated_at ? formatShort(item.last_updated_at) : '-' }}
              </span>
            </div>
          </div>
        </div>
        <div v-else class="empty-hint">
          {{ auth.isAdmin ? '还没有人填写玩家段位位置' : '你暂未维护过玩家段位位置' }}
        </div>
      </section>

      <!-- 第三部分：底部双栏（最近场次 + 最新押金流水） -->
      <div class="feed-grid">
        <section class="panel feed-panel">
          <div class="feed-head">
            <span class="section-title">本区间最近场次</span>
            <el-button
              link
              type="primary"
              @click="router.push({ name: 'reports', query: { tab: 'records' } })"
            >
              全部场次
            </el-button>
          </div>

          <div v-if="sessions.length" class="feed-list">
            <div v-for="row in sessions" :key="row.id" class="feed-row">
              <div class="fr-main">
                <div class="fr-title">
                  <span>{{ row.name }}</span>
                  <span class="dim-tag">{{ row.player_count }}人</span>
                </div>
                <div class="fr-sub">
                  {{ row.players.map((x: SessionPlayerRow) => x.game_id).join('、') || '无玩家' }}
                </div>
              </div>
              <div class="fr-right">
                <b class="mono">¥{{ formatCents(row.tea_total_cents) }}</b>
                <span class="muted small">{{ formatShort(row.played_at) }} · {{ row.operator?.display_name || '-' }}</span>
              </div>
            </div>
          </div>
          <div v-else class="empty-hint">该区间暂无场次</div>
        </section>

        <section class="panel feed-panel">
          <div class="feed-head">
            <span class="section-title">全店最新流水</span>
            <el-button link type="primary" @click="router.push({ name: 'reports' })">
              全部流水
            </el-button>
          </div>

          <div v-if="overview?.recent_records?.length" class="feed-list">
            <div v-for="row in overview.recent_records.slice(0, 8)" :key="row.id" class="feed-row">
              <div class="fr-main">
                <div class="fr-title">
                  <span>{{ row.player.game_id }}</span>
                  <span class="muted small">{{ row.reason_label }}</span>
                </div>
                <div class="fr-sub">
                  {{ formatShort(row.created_at) }} · 操作人 {{ row.operator?.display_name || '-' }}
                  <template v-if="row.note"> · {{ row.note }}</template>
                </div>
              </div>
              <div class="fr-right">
                <MoneyText :cents="row.signed_amount_cents" change />
                <span class="muted small mono">余 ¥{{ formatCents(row.balance_after_cents) }}</span>
              </div>
            </div>
          </div>
          <div v-else class="empty-hint">暂无流水</div>
        </section>
      </div>
    </template>

    <SalaryPayDialog
      v-if="auth.canPaySalary"
      v-model="payVisible"
      :date-from="range[0]"
      :date-to="range[1]"
      @paid="loadAll"
    />

    <el-dialog
      v-if="auth.canPaySalary"
      v-model="quickLinkVisible"
      title="微信快捷发薪链接"
      width="500px"
    >
      <div v-loading="quickLinkLoading" class="ql-body">
        <div class="muted small" style="line-height: 1.6; margin-bottom: 10px">
          将此链接发送到微信「文件传输助手」或自己聊天框保存。点开即自动续接上次发薪并核对明细，只需点 1 下即可完成发薪并复制「差额与工资单」。
          <br />
          <b>安全说明：</b>该链接免登录直达，仅限本门店发薪与看工资单（无法进入后台其他页面）；如泄露可随时点击「重置链接」使其立即失效。
        </div>
        <el-input :model-value="quickLinkUrl" readonly placeholder="正在生成链接..." />
      </div>
      <template #footer>
        <div style="display: flex; justify-content: space-between; width: 100%">
          <el-button type="danger" plain :loading="quickLinkLoading" @click="resetQuickLink">
            重置链接
          </el-button>
          <div style="display: flex; gap: 8px">
            <el-button :disabled="!quickLinkUrl" @click="previewQuickLink">新标签预览</el-button>
            <el-button type="primary" :disabled="!quickLinkUrl" @click="copyQuickLink">
              复制链接
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Lock, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { overviewApi, salaryApi, sessionApi, summaryApi } from '@/api'
import type {
  AccountMaintenanceSummary,
  OperatorSummary,
  OperatorSummaryRow,
  OverviewPayload,
  SalaryHandoverInfo,
  SessionPlayerRow,
  SessionRow,
} from '@/api/types'
import MoneyText from '@/components/common/MoneyText.vue'
import SalaryPayDialog from '@/components/summary/SalaryPayDialog.vue'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'
import {
  formatShort,
  momentShortcuts,
  recentMorningRange,
  todayText,
  withSeconds,
} from '@/utils/datetime'
import { formatCents } from '@/utils/money'
import { buildPayrollTexts as formatPayrollTexts, copyPlainText } from '@/utils/payrollText'

const router = useRouter()
const route = useRoute()
const app = useAppStore()
const auth = useAuthStore()

const MOMENT_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/

function queryRange(): [string, string] | null {
  const from = typeof route.query.from === 'string' ? route.query.from : ''
  const to = typeof route.query.to === 'string' ? route.query.to : ''
  if (MOMENT_RE.test(from) && MOMENT_RE.test(to)) return [withSeconds(from), withSeconds(to)]
  return null
}

function initialRange(): { value: [string, string]; needAutoContinue: boolean } {
  const fromUrl = queryRange()
  if (fromUrl) return { value: fromUrl, needAutoContinue: false }
  const todaySaved = app.getTodaySummaryRange()
  if (todaySaved) {
    return {
      value: [withSeconds(todaySaved[0]), withSeconds(todaySaved[1])],
      needAutoContinue: false,
    }
  }
  return { value: recentMorningRange(1), needAutoContinue: true }
}

const day = todayText()
const init = initialRange()
const range = ref<[string, string]>(init.value)
const pad2 = (n: number) => String(n).padStart(2, '0')
const formatLocalMoment = (d: Date) =>
  `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`

function rangeUntilNowDates(): [Date, Date] {
  const now = new Date()
  const curStart = range.value?.[0] ? new Date(range.value[0]) : null
  const start =
    curStart && !Number.isNaN(curStart.getTime()) && curStart <= now
      ? curStart
      : new Date(now.getFullYear(), now.getMonth(), now.getDate(), 0, 0, 0)
  return [start, now]
}

function applyRangeUntilNow() {
  const [start, now] = rangeUntilNowDates()
  range.value = [formatLocalMoment(start), formatLocalMoment(now)]
  onManualRangeChange()
}

const shortcuts = [
  ...momentShortcuts(),
  {
    text: '截止现在 (Now)',
    value: rangeUntilNowDates,
  },
]

const overview = ref<OverviewPayload | null>(null)
const data = ref<OperatorSummary>({
  date_from: day,
  date_to: day,
  dividend_mode: 'percent',
  dividend_rate_percent: 50,
  dividend_fixed_cents: 0,
  rows: [],
  totals: {
    session_count: 0,
    player_times: 0,
    tea_cents: 0,
    add_deposit_cents: 0,
    refund_cents: 0,
    cash_diff_cents: 0,
    dividend_cents: 0,
  },
})

const sessions = ref<SessionRow[]>([])
const accountMaint = ref<AccountMaintenanceSummary | null>(null)
const payVisible = ref(false)
const sinceLastPayLoading = ref(false)
const quickLinkVisible = ref(false)
const quickLinkLoading = ref(false)
const quickLinkToken = ref('')
const quickLinkUrl = computed(() =>
  quickLinkToken.value ? `${window.location.origin}/quick-salary?t=${quickLinkToken.value}` : '',
)
const handover = ref<SalaryHandoverInfo | null>(null)
const handoverEventsVisible = ref(false)
const loading = ref(false)
const error = ref(false)
const loaded = ref(false)
let loadSeq = 0

const firstAfterHandoverIdx = computed(() =>
  (handover.value?.events || []).findIndex((ev) => ev.is_after),
)

function onManualRangeChange() {
  handoverEventsVisible.value = false
  if (handover.value) {
    handover.value = null
  }
  void loadSummary()
}

function applyAltEnd() {
  if (!handover.value?.alt_end) return
  range.value = [range.value[0], handover.value.alt_end]
  handover.value = {
    ...handover.value,
    overlap: false,
    summary: `已切换至早班开始前：${handover.value.alt_end.slice(11, 19)}`,
    alt_end: null,
    alt_label: null,
  }
  void loadSummary()
}

function goLowDepositPlayers() {
  router.push({ name: 'pos', query: { level: 'low' } })
}

function goNegativePlayers() {
  router.push({ name: 'pos', query: { level: 'negative' } })
}

function goMissingAccountPlayers() {
  router.push({ name: 'pos', query: { missing_account: '1' } })
}

const maintPercent = computed(() => {
  const m = accountMaint.value
  if (!m || !m.total_players) return 0
  return Math.min(100, Math.round((m.filled_count / m.total_players) * 100))
})

async function loadOverview() {
  try {
    const payload = await overviewApi.get()
    overview.value = payload
    app.today = payload.today
    app.todayLoaded = true
    app.todayError = false
  } catch {
    /* keep previous overview if any */
  }
}

async function loadSummary() {
  reportVisible.value = false
  reportText.value = ''
  const [from, to] = range.value || [day, day]
  if (MOMENT_RE.test(from) && MOMENT_RE.test(to)) {
    app.setSummaryRange([from, to])
  }
  const seq = ++loadSeq
  loading.value = true
  error.value = false
  try {
    const [summary, page, maint] = await Promise.all([
      summaryApi.operators(from, to),
      sessionApi.list({ date_from: from, date_to: to, page: 1, page_size: 8 }),
      summaryApi.accountMaintenance(from, to),
    ])
    if (seq !== loadSeq) return
    data.value = summary
    sessions.value = page.items
    accountMaint.value = maint
    loaded.value = true
  } catch {
    if (seq !== loadSeq) return
    error.value = true
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function loadAll() {
  await Promise.all([loadOverview(), loadSummary()])
}

async function viewSinceLastPay() {
  if (sinceLastPayLoading.value) return
  sinceLastPayLoading.value = true
  try {
    const w = await summaryApi.sinceLastPay()
    range.value = [w.start, w.end]
    handover.value = null
    handoverEventsVisible.value = false
    await loadSummary()
    ElMessage.success(
      w.source === 'last_paid'
        ? `已切换至上次发薪到现在：${w.start} ~ ${w.end}`
        : `暂无发薪记录，已用默认区间：${w.start} ~ ${w.end}`,
    )
  } catch {
    // http 拦截器已提示错误
  } finally {
    sinceLastPayLoading.value = false
  }
}

async function continueFromLastPay() {
  try {
    const w = await salaryApi.nextWindow()
    range.value = [w.start, w.end]
    handover.value = w.handover || null
    handoverEventsVisible.value = false
    await loadSummary()
    ElMessage.success(
      w.source === 'last_paid'
        ? `已续接上次发薪：${w.start} ~ ${w.end}`
        : `暂无发薪记录，已用建议区间：${w.start} ~ ${w.end}`,
    )
  } catch {
    ElMessage.error('续接失败，请重试')
  }
}

const displayRows = computed<OperatorSummaryRow[]>(() =>
  data.value.rows
    .filter(
      (row) =>
        row.session_count !== 0 ||
        row.add_deposit_cents !== 0 ||
        row.refund_cents !== 0 ||
        row.cash_diff_cents !== 0 ||
        row.dividend_cents !== 0,
    )
    .slice()
    .sort(
      (a, b) =>
        b.session_count - a.session_count ||
        b.cash_diff_cents - a.cash_diff_cents ||
        (a.user?.id ?? 0) - (b.user?.id ?? 0),
    ),
)

function rowRateLabel(row: OperatorSummaryRow): string {
  if (!auth.isAdmin) return ''
  if (data.value.dividend_mode === 'fixed') return '每局固定'
  const rate = row.dividend_rate_percent ?? data.value.dividend_rate_percent ?? 0
  return `${rate}% · ${row.dividend_rate_custom ? '自定义' : '默认'}`
}

function summaryMethod({ columns }: { columns: unknown[] }): string[] {
  const t = data.value.totals
  return columns.map((_column, index) => {
    switch (index) {
      case 0:
        return '总计'
      case 1:
        return String(t.session_count)
      case 2:
        return String(t.player_times)
      case 3:
        return `¥${formatCents(t.tea_cents)}`
      case 4:
        return `¥${formatCents(t.add_deposit_cents)}`
      case 5:
        return `¥${formatCents(t.refund_cents)}`
      case 6:
        return `¥${formatCents(t.cash_diff_cents)}`
      case 7:
        return `¥${formatCents(t.dividend_cents)}`
      default:
        return ''
    }
  })
}

const reportVisible = ref(false)
const reportText = ref('')
const channelIncomeText = ref('')
const reportRows = computed(() =>
  Math.min(24, Math.max(6, reportText.value.split('\n').length)),
)

async function openQuickLinkDialog() {
  quickLinkVisible.value = true
  quickLinkLoading.value = true
  try {
    const res = await salaryApi.ensureQuickLink(false)
    quickLinkToken.value = res.token
  } catch {
    ElMessage.error('快捷链接获取失败')
  } finally {
    quickLinkLoading.value = false
  }
}

async function resetQuickLink() {
  try {
    await ElMessageBox.confirm(
      '重置后之前保存的快捷发薪链接将立即失效，需要重新复制发到微信。确认重置？',
      '重置快捷发薪链接',
      { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  quickLinkLoading.value = true
  try {
    const res = await salaryApi.ensureQuickLink(true)
    quickLinkToken.value = res.token
    ElMessage.success('已重置快捷发薪链接，旧链接已失效')
  } catch {
    ElMessage.error('重置失败')
  } finally {
    quickLinkLoading.value = false
  }
}

function copyQuickLink() {
  if (!quickLinkUrl.value) return
  void copyPlainText(quickLinkUrl.value, '快捷发薪链接已复制，可直接发到微信保存')
}

function previewQuickLink() {
  if (!quickLinkUrl.value) return
  window.open(quickLinkUrl.value, '_blank', 'noopener')
}

function buildPayrollTexts(): { payroll: string; income: string } {
  const [from, to] = range.value || [day, day]
  return formatPayrollTexts({
    dateFrom: from,
    dateTo: to,
    rows: displayRows.value,
    totals: data.value.totals,
  })
}

function generateReport() {
  const { payroll, income } = buildPayrollTexts()
  reportText.value = payroll
  channelIncomeText.value = income
  reportVisible.value = true
  void copyPlainText(payroll, '工资单已复制（不含频道收入，可直接发工资群）')
}

function copyReport() {
  void copyPlainText(reportText.value, '工资单已复制（不含频道收入，可直接发工资群）')
}

function copyChannelIncome() {
  const { payroll, income } = buildPayrollTexts()
  reportText.value = payroll
  channelIncomeText.value = income
  void copyPlainText(income, `已复制：${income}`)
}

onMounted(async () => {
  if (init.needAutoContinue && auth.canPaySalary) {
    await Promise.all([
      loadOverview(),
      (async () => {
        try {
          const w = await salaryApi.nextWindow()
          range.value = [w.start, w.end]
          handover.value = w.handover || null
        } catch {
          // 续接接口异常时回落默认区间
        }
        await loadSummary()
      })(),
    ])
    return
  }
  await loadAll()
})

watch(
  () => app.sessionTick,
  () => void loadAll(),
)
</script>

<style scoped>
.today-board {
  margin-bottom: 16px;
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.kpi-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 15px 17px;
  border-radius: var(--app-radius-md);
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  box-shadow: var(--app-panel-shadow), var(--app-panel-highlight);
  overflow: hidden;
  transition: border-color 0.15s ease, transform 0.15s ease;
}

.kpi-card::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2.5px;
  background: transparent;
}

.kpi-card.accent-success::before {
  background: var(--el-color-success);
}
.kpi-card.accent-danger::before {
  background: var(--el-color-danger);
}
.kpi-card.accent-primary::before {
  background: var(--app-primary);
}
.kpi-card.accent-warn::before {
  background: var(--el-color-warning);
}
.kpi-card.accent-neutral::before {
  background: var(--app-border-strong);
}

.kpi-card.clickable:hover {
  border-color: var(--app-primary);
  transform: translateY(-1px);
}

.kpi-card.alert {
  background: var(--app-warning-soft);
  border-color: rgba(245, 181, 68, 0.35);
}

.kpi-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-muted);
}

.kpi-val {
  font-size: 25px;
  font-weight: 700;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
}

.kpi-sub {
  font-size: 11.5px;
  color: var(--app-text-muted);
}

.kpi-breakdown {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.kpi-neg-link {
  border: none;
  background: transparent;
  padding: 0;
  font: inherit;
  color: var(--el-color-danger);
  cursor: pointer;
}

.kpi-neg-link:hover {
  text-decoration: underline;
}

.summary-section {
  padding: 16px 18px;
  margin-bottom: 16px;
}

.sum-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.sh-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sh-left .section-title {
  margin: 0;
  font-size: 15px;
}

.rule-pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--app-primary-soft);
  color: var(--app-primary);
  font-size: 11.5px;
  font-weight: 600;
}

.admin-lock-icon {
  font-size: 14px;
  color: var(--el-color-warning);
  cursor: help;
}

.handover-box {
  margin-bottom: 12px;
  border-radius: var(--app-radius-sm);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  overflow: hidden;
}

.handover-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 12px;
  font-size: 12.5px;
}

.handover-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: none;
}

.handover-dot.ok {
  background: var(--el-color-success);
}

.handover-dot.warn {
  background: var(--el-color-warning);
}

.handover-text {
  color: var(--el-text-color-regular);
}

.handover-events {
  border-top: 1px dashed var(--app-border);
  padding: 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: var(--app-bg-panel);
}

.he-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  padding: 2px 4px;
  border-radius: 4px;
}

.he-row.after {
  opacity: 0.72;
}

.he-time {
  color: var(--app-text-muted);
  width: 68px;
}

.he-op {
  font-weight: 600;
  min-width: 72px;
}

.he-shift {
  font-size: 10.5px;
  padding: 0 6px;
  border-radius: 999px;
}

.he-shift.night {
  background: var(--app-bg-subtle);
  color: var(--app-text-muted);
}

.he-shift.morning {
  background: var(--app-primary-soft);
  color: var(--app-primary);
}

.handover-cut-line {
  margin: 4px 0;
  padding: 3px 10px;
  border-radius: 4px;
  background: var(--app-warning-soft);
  color: var(--el-color-warning);
  font-size: 11.5px;
  font-weight: 600;
}

.maint-section {
  padding: 14px 18px;
  margin-bottom: 16px;
}

.maint-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.maint-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.maint-progress {
  margin-bottom: 12px;
}

.maint-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 10px;
}

.maint-card {
  padding: 10px 12px;
  border-radius: var(--app-radius-sm, 8px);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.mc-row-top,
.mc-row-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.mc-user {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 13.5px;
}

.mc-period {
  font-size: 11.5px;
  font-weight: 650;
  color: var(--el-color-success);
  font-variant-numeric: tabular-nums;
}

.mc-total {
  font-size: 12.5px;
  color: var(--app-text-main);
  font-variant-numeric: tabular-nums;
}

.mc-total b {
  font-size: 14.5px;
  color: var(--app-primary);
}

.income-preview-row {
  margin-top: 8px;
  padding: 7px 10px;
  border-radius: 6px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  font-size: 13px;
}

.rate-custom {
  color: var(--app-primary);
  font-weight: 600;
}

.sh-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.period-strip {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.ps-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 12px;
  border-radius: var(--app-radius-sm);
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.ps-item span {
  font-size: 11.5px;
  color: var(--app-text-muted);
}

.ps-item b {
  font-size: 17px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.diff-in {
  color: var(--el-color-success);
  font-variant-numeric: tabular-nums;
}

.diff-out {
  color: var(--el-color-danger);
  font-variant-numeric: tabular-nums;
}

.div {
  color: var(--app-primary);
}

.report-box {
  margin-top: 14px;
}

.report-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

.feed-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}

.feed-panel {
  padding: 14px 16px;
}

.feed-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.feed-head .section-title {
  margin: 0;
}

.feed-list {
  display: flex;
  flex-direction: column;
}

.feed-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 0;
  border-bottom: 1px solid var(--app-border);
}

.feed-row:last-child {
  border-bottom: none;
}

.fr-main {
  min-width: 0;
  flex: 1;
}

.fr-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
}

.fr-sub {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--app-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fr-right {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  flex: none;
}

.small {
  font-size: 11.5px;
}

.summary-cards {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.summary-card {
  padding: 12px;
  border-radius: var(--app-radius-sm);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
}

.sc-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
}

.sc-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
  font-size: 12px;
}

.sc-grid > div {
  display: flex;
  flex-direction: column;
}

.sc-grid span {
  font-size: 11px;
  color: var(--app-text-muted);
}

.state-panel {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 24px;
}

.state-title {
  font-size: 16px;
  font-weight: 600;
}

.state-loading {
  min-height: 180px;
  align-items: center;
  justify-content: center;
}

@media (max-width: 960px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .period-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .feed-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 768px) {
  .period-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .sh-actions {
    width: 100%;
  }

  .sh-actions .el-date-editor {
    flex: 1 1 100%;
  }
}
</style>
