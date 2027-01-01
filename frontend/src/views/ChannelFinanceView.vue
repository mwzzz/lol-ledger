<template>
  <div class="page channel-finance-view">
    <div class="page-head">
      <div class="title-wrap">
        <span class="page-title">频道收支</span>
        <el-tooltip content="仅管理员可见" placement="top">
          <el-icon class="admin-lock-icon"><Lock /></el-icon>
        </el-tooltip>
      </div>
      <span class="page-sub">发工资自动计入频道收入 · 手动登记支出、其他收入与凭证图片</span>
      <div class="spacer"></div>
      <div class="head-actions">
        <el-button size="small" :icon="Setting" @click="openSettings('presets')">
          收支设置
        </el-button>
        <el-button size="small" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button
          type="primary"
          size="large"
          :icon="Plus"
          class="record-btn-primary"
          @click="openCreate()"
        >
          记一笔
        </el-button>
      </div>
    </div>

    <!-- 顶部汇总：全历史总余额 + 当前区间收支 -->
    <section class="kpi-grid">
      <div class="kpi-card accent-primary">
        <div class="kpi-top">
          <span class="kpi-label">频道当前总余额（全历史）</span>
          <el-button link type="primary" size="small" @click="openSettings('opening')">
            调整期初
          </el-button>
        </div>
        <b class="kpi-val mono" :class="balance.current_balance_cents < 0 ? 'diff-out' : 'diff-in'">
          ¥{{ formatCents(balance.current_balance_cents) }}
        </b>
        <small class="kpi-sub">
          期初 ¥{{ formatCents(balance.opening_balance_cents) }} + 累计收入 ¥{{
            formatCents(balance.all_income_cents)
          }}
          − 累计支出 ¥{{ formatCents(balance.all_expense_cents) }}
        </small>
      </div>

      <div class="kpi-card accent-success">
        <span class="kpi-label">{{ rangeLabel }}收入</span>
        <b class="kpi-val mono diff-in">+¥{{ formatCents(periodSummary.income_cents) }}</b>
        <small class="kpi-sub">来自发工资自动入账及手动其他收入</small>
      </div>

      <div class="kpi-card accent-danger">
        <span class="kpi-label">{{ rangeLabel }}支出</span>
        <b class="kpi-val mono diff-out">-¥{{ formatCents(periodSummary.expense_cents) }}</b>
        <small class="kpi-sub">管理员手工登记的有效支出</small>
      </div>

      <div
        class="kpi-card"
        :class="periodSummary.net_cents < 0 ? 'accent-danger' : 'accent-neutral'"
      >
        <span class="kpi-label">{{ rangeLabel }}净结余</span>
        <b class="kpi-val mono" :class="periodSummary.net_cents < 0 ? 'diff-out' : 'diff-in'">
          {{ periodSummary.net_cents >= 0 ? '+' : '' }}¥{{ formatCents(periodSummary.net_cents) }}
        </b>
        <small class="kpi-sub">
          有效 {{ periodSummary.live_count }} 笔
          <template v-if="periodSummary.voided_count > 0">
            · 已作废 {{ periodSummary.voided_count }} 笔
          </template>
        </small>
      </div>
    </section>

    <!-- 筛选栏 -->
    <section class="panel filter-panel">
      <div class="pos-seg" role="tablist">
        <button
          type="button"
          class="pos-seg-btn"
          :class="{ active: preset === 'this_month' }"
          @click="applyPreset('this_month')"
        >
          本月
        </button>
        <button
          type="button"
          class="pos-seg-btn"
          :class="{ active: preset === 'last_month' }"
          @click="applyPreset('last_month')"
        >
          上月
        </button>
        <button
          type="button"
          class="pos-seg-btn"
          :class="{ active: preset === 'all' }"
          @click="applyPreset('all')"
        >
          全部
        </button>
      </div>

      <el-date-picker
        v-model="dateRange"
        type="daterange"
        value-format="YYYY-MM-DD"
        format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        clearable
        style="width: 256px"
        @change="onDateChange"
      />

      <el-select v-model="kindFilter" style="width: 118px" @change="reload">
        <el-option label="全部类型" value="all" />
        <el-option label="仅看收入" value="income" />
        <el-option label="仅看支出" value="expense" />
      </el-select>

      <el-select v-model="statusFilter" style="width: 122px" @change="reload">
        <el-option label="全部状态" value="all" />
        <el-option label="仅看有效" value="live" />
        <el-option label="已作废" value="voided" />
      </el-select>

      <el-input
        v-model="keyword"
        placeholder="搜原因 / 经手人 / 登记人"
        clearable
        style="width: 210px"
        @keyup.enter="reload"
        @clear="reload"
      />
      <el-button @click="reload">查询</el-button>
    </section>

    <!-- 明细列表 -->
    <section class="panel list-panel">
      <div class="section-head">
        <span class="section-title">收支明细</span>
        <span class="muted small">共 {{ total }} 条（已作废记录不计入余额）</span>
        <div class="spacer"></div>
        <el-pagination
          v-if="total > pageSize"
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="prev, pager, next"
          small
          @current-change="load"
        />
      </div>

      <el-table
        v-loading="loading"
        :data="items"
        class="desktop-only"
        :row-class-name="tableRowClass"
        empty-text="当前筛选条件下暂无收支记录"
      >
        <el-table-column label="日期" width="124">
          <template #default="{ row }">
            <div class="cell-main mono">{{ row.occurred_on }}</div>
            <div class="cell-sub">{{ formatShort(row.created_at) }}</div>
          </template>
        </el-table-column>

        <el-table-column label="类型 / 来源" width="142">
          <template #default="{ row }">
            <div class="tag-pair">
              <el-tag
                :type="row.kind === 'income' ? 'success' : 'danger'"
                size="small"
                effect="plain"
              >
                {{ row.kind === 'income' ? '收入' : '支出' }}
              </el-tag>
              <el-tag
                :type="row.source === 'salary' ? 'primary' : 'info'"
                size="small"
                effect="light"
              >
                {{ row.source === 'salary' ? '发薪自动' : '手动' }}
              </el-tag>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="金额" width="128" align="right">
          <template #default="{ row }">
            <b
              class="mono amount-text"
              :class="
                row.voided
                  ? 'muted line-through'
                  : row.kind === 'income'
                    ? 'diff-in'
                    : 'diff-out'
              "
            >
              {{ row.kind === 'income' ? '+' : '-' }}¥{{ formatCents(row.amount_cents) }}
            </b>
          </template>
        </el-table-column>

        <el-table-column label="余额（变后 / 变前）" width="142" align="right">
          <template #default="{ row }">
            <template
              v-if="
                !row.voided &&
                row.balance_after_cents !== null &&
                row.balance_after_cents !== undefined
              "
            >
              <div
                class="cell-main mono"
                :class="{ 'diff-out': row.balance_after_cents < 0 }"
              >
                ¥{{ formatCents(row.balance_after_cents) }}
              </div>
              <div class="cell-sub mono">
                前 ¥{{ formatCents(row.balance_before_cents) }}
              </div>
            </template>
            <span v-else class="muted small">—</span>
          </template>
        </el-table-column>

        <el-table-column label="原因 / 说明" min-width="220">
          <template #default="{ row }">
            <div class="cell-main" :class="{ 'muted line-through': row.voided }">
              {{ row.reason || '-' }}
            </div>
            <div
              v-if="row.source === 'salary' && (row.salary_period_start || row.salary_period_end)"
              class="cell-sub"
            >
              统计时段：{{ formatMoment(row.salary_period_start) }} 至
              {{ formatMoment(row.salary_period_end) }}
            </div>
            <div v-if="row.voided" class="cell-sub void-info">
              已作废 · {{ formatShort(row.voided_at) }}
              <template v-if="row.voided_by"> · {{ row.voided_by.display_name }}</template>
              <template v-if="row.void_note"> · {{ row.void_note }}</template>
            </div>
          </template>
        </el-table-column>

        <el-table-column label="经手 / 登记人" width="146">
          <template #default="{ row }">
            <div class="cell-main">{{ row.handler_name || '-' }}</div>
            <div class="cell-sub">登记：{{ row.recorder?.display_name || '-' }}</div>
          </template>
        </el-table-column>

        <el-table-column label="凭证" width="112">
          <template #default="{ row }">
            <el-button
              v-if="row.vouchers.length"
              link
              type="primary"
              :loading="viewerLoadingId === row.id"
              @click="openVouchers(row)"
            >
              查看 {{ row.vouchers.length }} 张
            </el-button>
            <span v-else class="muted small">-</span>
          </template>
        </el-table-column>

        <el-table-column label="操作" width="128" align="right">
          <template #default="{ row }">
            <template v-if="row.editable || row.voidable || row.restorable">
              <el-button v-if="row.editable" link type="primary" @click="openEdit(row)">
                编辑
              </el-button>
              <el-button v-if="row.voidable" link type="danger" @click="openVoid(row)">
                作废
              </el-button>
              <el-button
                v-if="row.restorable"
                link
                type="primary"
                :loading="restoringId === row.id"
                @click="confirmRestore(row)"
              >
                恢复
              </el-button>
            </template>
            <span v-else-if="row.source === 'salary' && !row.voided" class="muted small">
              发薪联动
            </span>
            <span v-else class="muted small">已作废</span>
          </template>
        </el-table-column>
      </el-table>

      <!-- 移动端卡片视图 -->
      <div v-if="items.length" class="mobile-only mobile-cards">
        <div
          v-for="row in items"
          :key="row.id"
          class="mobile-card"
          :class="{ 'is-voided': row.voided }"
        >
          <div class="mc-top">
            <div class="tag-pair">
              <el-tag
                :type="row.kind === 'income' ? 'success' : 'danger'"
                size="small"
                effect="plain"
              >
                {{ row.kind === 'income' ? '收入' : '支出' }}
              </el-tag>
              <el-tag
                :type="row.source === 'salary' ? 'primary' : 'info'"
                size="small"
                effect="light"
              >
                {{ row.source === 'salary' ? '发薪自动' : '手动' }}
              </el-tag>
              <span class="muted small mono">{{ row.occurred_on }}</span>
            </div>
            <b
              class="mono"
              :class="
                row.voided
                  ? 'muted line-through'
                  : row.kind === 'income'
                    ? 'diff-in'
                    : 'diff-out'
              "
            >
              {{ row.kind === 'income' ? '+' : '-' }}¥{{ formatCents(row.amount_cents) }}
            </b>
          </div>

          <div
            v-if="
              !row.voided &&
              row.balance_after_cents !== null &&
              row.balance_after_cents !== undefined
            "
            class="mc-balance muted small mono"
          >
            余额 ¥{{ formatCents(row.balance_before_cents) }} →
            <b :class="row.balance_after_cents < 0 ? 'diff-out' : 'bal-after'">
              ¥{{ formatCents(row.balance_after_cents) }}
            </b>
          </div>

          <div class="mc-reason" :class="{ 'muted line-through': row.voided }">
            {{ row.reason || '-' }}
          </div>

          <div v-if="row.voided" class="cell-sub void-info">
            已作废
            <template v-if="row.void_note"> · {{ row.void_note }}</template>
          </div>

          <div class="mc-foot">
            <span class="muted small">
              <template v-if="row.handler_name">经手：{{ row.handler_name }} · </template>
              登记：{{ row.recorder?.display_name || '-' }}
            </span>
            <div class="mc-actions">
              <el-button
                v-if="row.vouchers.length"
                link
                size="small"
                type="primary"
                :loading="viewerLoadingId === row.id"
                @click="openVouchers(row)"
              >
                凭证({{ row.vouchers.length }})
              </el-button>
              <el-button v-if="row.editable" link size="small" type="primary" @click="openEdit(row)">
                编辑
              </el-button>
              <el-button v-if="row.voidable" link size="small" type="danger" @click="openVoid(row)">
                作废
              </el-button>
              <el-button
                v-if="row.restorable"
                link
                size="small"
                type="primary"
                :loading="restoringId === row.id"
                @click="confirmRestore(row)"
              >
                恢复
              </el-button>
            </div>
          </div>
        </div>
      </div>
      <el-empty
        v-else-if="!loading"
        class="mobile-only"
        description="当前筛选条件下暂无收支记录"
        :image-size="72"
      />
    </section>

    <!-- 新建 / 编辑对话框 -->
    <ChannelFinanceEntryDialog
      v-model="entryDialogVisible"
      :mode="entryDialogMode"
      :initial-kind="entryDialogInitialKind"
      :presets="config.expense_presets"
      :default-preset="config.default_expense_preset"
      :entry="editingEntry"
      @saved="load"
      @open-presets="openSettings('presets')"
    />

    <!-- 收支设置弹窗（支出预设 + 期初结余） -->
    <ChannelFinanceSettingsDialog
      v-model="settingsVisible"
      :config="config"
      :initial-tab="settingsTab"
      @saved="load"
    />

    <!-- 作废确认弹窗 -->
    <el-dialog
      v-model="voidVisible"
      title="作废这条频道收支记录？"
      width="420px"
      :close-on-click-modal="false"
    >
      <div v-if="voidTarget" class="void-preview">
        <div>
          <b>{{ voidTarget.occurred_on }}</b>
          <span class="void-type">
            {{
              voidTarget.source === 'salary'
                ? '发薪自动收入'
                : voidTarget.kind === 'income'
                  ? '其他收入'
                  : '支出'
            }}
          </span>
          <b class="mono">¥{{ formatCents(voidTarget.amount_cents) }}</b>
        </div>
        <div class="muted small">{{ voidTarget.reason }}</div>
      </div>
      <p v-if="voidTarget?.source === 'salary'" class="muted small">
        仅作废本条频道收入，置灰留痕且不再计入频道余额与区间统计，<b>不会撤销员工工资与押金</b>；后续如需可点击「恢复」。
      </p>
      <p v-else class="muted small">
        作废后该笔记录会置灰留痕，不再计入频道余额与区间统计，且不可恢复。
      </p>
      <el-input
        v-model="voidNote"
        maxlength="200"
        :placeholder="
          voidTarget?.source === 'salary'
            ? '作废原因（可选，如：当日收入已并入期初）'
            : '作废原因（可选，如：金额写错重录）'
        "
      />
      <template #footer>
        <el-button @click="voidVisible = false">取消</el-button>
        <el-button type="danger" :loading="voidSaving" @click="confirmVoid">确认作废</el-button>
      </template>
    </el-dialog>

    <!-- 凭证图片轮播大图查看器 -->
    <el-image-viewer
      v-if="viewerUrls.length"
      :url-list="viewerUrls"
      @close="closeViewer"
    />
  </div>
</template>

<script setup lang="ts">
import { Lock, Plus, Refresh, Setting } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { channelFinanceApi } from '@/api'
import type {
  ChannelFinanceBalance,
  ChannelFinanceConfig,
  ChannelFinanceEntry,
  ChannelFinancePeriodSummary,
} from '@/api/types'
import ChannelFinanceEntryDialog from '@/components/channel/ChannelFinanceEntryDialog.vue'
import ChannelFinanceSettingsDialog from '@/components/channel/ChannelFinanceSettingsDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { formatMoment, formatShort, todayText } from '@/utils/datetime'
import { formatCents } from '@/utils/money'

type Preset = 'this_month' | 'last_month' | 'all' | 'custom'

const auth = useAuthStore()
const loading = ref(false)
const page = ref(1)
const pageSize = 50
const total = ref(0)

const items = ref<ChannelFinanceEntry[]>([])
const config = ref<ChannelFinanceConfig>({
  opening_balance_cents: 0,
  opening_note: '',
  expense_presets: [
    { label: '7连败', default_amount_cents: null },
    { label: '辅助三胜', default_amount_cents: null },
    { label: '五杀', default_amount_cents: null },
  ],
  default_expense_preset: '7连败',
  updated_by: null,
  updated_at: null,
})
const balance = ref<ChannelFinanceBalance>({
  opening_balance_cents: 0,
  all_income_cents: 0,
  all_expense_cents: 0,
  current_balance_cents: 0,
})
const periodSummary = ref<ChannelFinancePeriodSummary>({
  income_cents: 0,
  expense_cents: 0,
  net_cents: 0,
  live_count: 0,
  voided_count: 0,
})

const preset = ref<Preset>('this_month')
const dateRange = ref<[string, string] | null>(monthRange(0))
const kindFilter = ref<'all' | 'income' | 'expense'>('all')
const statusFilter = ref<'all' | 'live' | 'voided'>('all')
const keyword = ref('')

// 新建 / 编辑对话框
const entryDialogVisible = ref(false)
const entryDialogMode = ref<'create' | 'edit'>('create')
const entryDialogInitialKind = ref<'income' | 'expense'>('expense')
const editingEntry = ref<ChannelFinanceEntry | null>(null)

// 收支设置对话框
const settingsVisible = ref(false)
const settingsTab = ref<'presets' | 'opening'>('presets')

// 作废确认对话框 / 恢复加载态
const voidVisible = ref(false)
const voidSaving = ref(false)
const voidTarget = ref<ChannelFinanceEntry | null>(null)
const voidNote = ref('')
const restoringId = ref<number | null>(null)

// 鉴权加载大图预览
const viewerLoadingId = ref<number | null>(null)
const viewerUrls = ref<string[]>([])

const rangeLabel = computed(() => {
  if (preset.value === 'this_month') return '本月'
  if (preset.value === 'last_month') return '上月'
  if (preset.value === 'all' || !dateRange.value) return '全部'
  return '区间'
})

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

function monthRange(offsetMonths: number): [string, string] {
  const now = new Date()
  const target = new Date(now.getFullYear(), now.getMonth() + offsetMonths, 1)
  const y = target.getFullYear()
  const m = target.getMonth() + 1
  const start = `${y}-${pad2(m)}-01`
  if (offsetMonths === 0) {
    return [start, todayText()]
  }
  const endObj = new Date(y, m, 0)
  return [start, `${y}-${pad2(m)}-${pad2(endObj.getDate())}`]
}

function applyPreset(next: 'this_month' | 'last_month' | 'all') {
  preset.value = next
  if (next === 'this_month') dateRange.value = monthRange(0)
  else if (next === 'last_month') dateRange.value = monthRange(-1)
  else dateRange.value = null
  reload()
}

function onDateChange(val: [string, string] | null) {
  preset.value = val ? 'custom' : 'all'
  reload()
}

function tableRowClass({ row }: { row: ChannelFinanceEntry }) {
  return row.voided ? 'row-voided' : ''
}

async function load() {
  if (!auth.isAdmin) return
  loading.value = true
  try {
    const res = await channelFinanceApi.list({
      date_from: dateRange.value?.[0] || undefined,
      date_to: dateRange.value?.[1] || undefined,
      kind: kindFilter.value,
      status: statusFilter.value,
      q: keyword.value.trim() || undefined,
      page: page.value,
      page_size: pageSize,
    })
    items.value = res.items
    total.value = res.total
    config.value = res.config
    balance.value = res.balance
    periodSummary.value = res.period_summary
  } finally {
    loading.value = false
  }
}

function reload() {
  page.value = 1
  void load()
}

function openCreate(kind: 'income' | 'expense' = 'expense') {
  entryDialogMode.value = 'create'
  entryDialogInitialKind.value = kind
  editingEntry.value = null
  entryDialogVisible.value = true
}

function openEdit(row: ChannelFinanceEntry) {
  entryDialogMode.value = 'edit'
  editingEntry.value = row
  entryDialogVisible.value = true
}

function openSettings(tab: 'presets' | 'opening' = 'presets') {
  settingsTab.value = tab
  settingsVisible.value = true
}

function openVoid(row: ChannelFinanceEntry) {
  voidTarget.value = row
  voidNote.value = ''
  voidVisible.value = true
}

async function confirmVoid() {
  if (!voidTarget.value) return
  voidSaving.value = true
  try {
    await channelFinanceApi.voidEntry(voidTarget.value.id, voidNote.value.trim())
    ElMessage.success('已作废该记录')
    voidVisible.value = false
    await load()
  } finally {
    voidSaving.value = false
  }
}

async function confirmRestore(row: ChannelFinanceEntry) {
  try {
    await ElMessageBox.confirm(
      `确认恢复 ${row.occurred_on} 的发薪自动收入（+¥${formatCents(row.amount_cents)}）吗？恢复后将重新计入频道总余额与区间收入。`,
      '恢复发薪自动收入',
      {
        type: 'info',
        confirmButtonText: '确认恢复',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }
  restoringId.value = row.id
  try {
    await channelFinanceApi.restoreEntry(row.id)
    ElMessage.success('已恢复该发薪自动收入')
    await load()
  } finally {
    restoringId.value = null
  }
}

function revokeViewerUrls() {
  for (const url of viewerUrls.value) {
    URL.revokeObjectURL(url)
  }
  viewerUrls.value = []
}

function closeViewer() {
  revokeViewerUrls()
}

async function openVouchers(row: ChannelFinanceEntry) {
  if (!row.vouchers.length) return
  viewerLoadingId.value = row.id
  revokeViewerUrls()
  try {
    const blobs = await Promise.all(
      row.vouchers.map((v) => channelFinanceApi.fetchVoucherBlob(v.id)),
    )
    viewerUrls.value = blobs.map((b) => URL.createObjectURL(b))
  } finally {
    viewerLoadingId.value = null
  }
}

onMounted(() => {
  void load()
})

onBeforeUnmount(() => {
  revokeViewerUrls()
})
</script>

<style scoped>
.channel-finance-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.title-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.admin-lock-icon {
  font-size: 14px;
  color: var(--el-color-warning);
  cursor: help;
}

.head-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.record-btn-primary {
  font-weight: 650;
  padding: 12px 24px;
  font-size: 15px;
  box-shadow: 0 4px 12px var(--app-primary-ring);
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.kpi-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
}

.kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.kpi-label {
  font-size: 12.5px;
  color: var(--app-text-muted);
}

.kpi-val {
  font-size: 22px;
  line-height: 1.25;
}

.kpi-sub {
  font-size: 12px;
  color: var(--app-text-muted);
}

.filter-panel {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 14px;
}

.list-panel {
  padding: 14px 16px;
}

.section-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.tag-pair {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.amount-text {
  font-size: 14px;
}

.void-info {
  color: var(--el-color-danger);
}

.line-through {
  text-decoration: line-through;
}

:deep(.row-voided td) {
  opacity: 0.65;
}

.void-preview {
  padding: 10px 12px;
  margin-bottom: 10px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.void-type {
  margin: 0 8px;
  color: var(--app-text-muted);
}

.mobile-cards {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mobile-card {
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.mobile-card.is-voided {
  opacity: 0.65;
}

.mc-top,
.mc-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.mc-balance {
  margin-bottom: 4px;
}

.bal-after {
  color: var(--app-text-main);
}

.mc-reason {
  font-size: 14px;
  font-weight: 500;
}

.mc-actions {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

@media (max-width: 960px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 600px) {
  .kpi-grid {
    grid-template-columns: 1fr;
  }

  .head-actions {
    width: 100%;
  }

  .record-btn-primary {
    width: 100%;
  }
}
</style>
