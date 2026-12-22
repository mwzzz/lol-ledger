<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { quickSalaryApi } from '@/api'
import type {
  OperatorSummary,
  PlayerOption,
  SalaryHandoverInfo,
  SalaryPayMethod,
  SalaryPreview,
  SalaryPreviewItem,
} from '@/api/types'
import { formatCents } from '@/utils/money'
import { buildPayrollTexts, copyPlainText, momentLabel } from '@/utils/payrollText'

interface Row extends SalaryPreviewItem {
  checked: boolean
}

const route = useRoute()
const token = computed(() => (typeof route.query.t === 'string' ? route.query.t.trim() : ''))

const loading = ref(false)
const submitting = ref(false)
const invalidMessage = ref('')
const shopName = ref('')
const operatorName = ref('')
const startText = ref('')
const endText = ref('')
const handover = ref<SalaryHandoverInfo | null>(null)
const summary = ref<OperatorSummary | null>(null)
const preview = ref<SalaryPreview | null>(null)
const rows = ref<Row[]>([])
const showTimeAdjust = ref(false)
const manualStart = ref('')
const manualEnd = ref('')
const justPaidBanner = ref('')

const pickerVisible = ref(false)
const pickingRow = ref<Row | null>(null)
const pickerKeyword = ref('')
const pickerOptions = ref<PlayerOption[]>([])
const pickerLoading = ref(false)
const pickerSaving = ref(false)

function errDetail(e: unknown, fallback: string): string {
  const resp = (e as { response?: { data?: { detail?: string } } })?.response
  return resp?.data?.detail || fallback
}

function isAuthError(e: unknown): boolean {
  const status = (e as { response?: { status?: number } })?.response?.status
  return status === 401 || status === 403
}

async function load(customRange?: { date_from: string; date_to: string }) {
  if (!token.value) {
    invalidMessage.value = '链接缺少发薪密钥，请回到看板「发工资 → 快捷链接」重新复制。'
    return
  }
  loading.value = true
  invalidMessage.value = ''
  try {
    const res = await quickSalaryApi.bootstrap(token.value, customRange)
    shopName.value = res.shop_name
    operatorName.value = res.operator_name
    startText.value = res.window.start
    endText.value = res.window.end
    manualStart.value = res.window.start
    manualEnd.value = res.window.end
    handover.value = res.window.handover || null
    summary.value = res.summary
    preview.value = res.preview
    rows.value = res.preview.items.map((item) => ({
      ...item,
      checked: !item.paid,
    }))
  } catch (e) {
    if (isAuthError(e)) {
      invalidMessage.value = errDetail(e, '快捷发薪链接无效或已失效，请前往看板重新获取。')
    } else {
      ElMessage.error(errDetail(e, '加载失败，请稍后重试'))
    }
  } finally {
    loading.value = false
  }
}

const unpaid = computed(() => rows.value.filter((row) => !row.paid))
const selected = computed(() => unpaid.value.filter((row) => row.checked))
const selectedWechat = computed(() =>
  selected.value.filter((row) => row.salary_pay_method === 'wechat'),
)
const selectedDeposit = computed(() =>
  selected.value.filter((row) => row.salary_pay_method !== 'wechat'),
)
const selectedUnbound = computed(() =>
  selectedDeposit.value.filter((row) => !row.salary_player_id),
)
const selectedTotal = computed(() =>
  selected.value.reduce((sum, row) => sum + row.amount_cents, 0),
)
const selectedWechatTotal = computed(() =>
  selectedWechat.value.reduce((sum, row) => sum + row.amount_cents, 0),
)
const selectedDepositTotal = computed(() =>
  selectedDeposit.value.reduce((sum, row) => sum + row.amount_cents, 0),
)

const payrollBundle = computed(() => {
  if (!summary.value || !startText.value || !endText.value) {
    return { payroll: '', income: '' }
  }
  const methodByUserId: Record<number, SalaryPayMethod> = {}
  for (const item of rows.value) {
    methodByUserId[item.user_id] = item.paid
      ? (item.paid_method || item.salary_pay_method)
      : item.salary_pay_method
  }
  return buildPayrollTexts({
    dateFrom: startText.value,
    dateTo: endText.value,
    rows: summary.value.rows,
    totals: summary.value.totals,
    methodByUserId,
  })
})

async function applyAltEnd() {
  const altEnd = handover.value?.alt_end
  if (!altEnd || !startText.value) return
  await load({ date_from: startText.value, date_to: altEnd })
}

async function applyManualRange() {
  if (!manualStart.value || !manualEnd.value) {
    ElMessage.warning('请选择完整的起止时间')
    return
  }
  await load({ date_from: manualStart.value, date_to: manualEnd.value })
  showTimeAdjust.value = false
}

function syncSummaryMethod(userId: number, method: SalaryPayMethod) {
  if (!summary.value) return
  const target = summary.value.rows.find((r) => r.user?.id === userId)
  if (target) target.salary_pay_method = method
}

async function openPicker(row: Row) {
  pickingRow.value = row
  pickerKeyword.value = ''
  pickerVisible.value = true
  await searchPlayers()
}

async function searchPlayers() {
  if (!token.value) return
  pickerLoading.value = true
  try {
    pickerOptions.value = await quickSalaryApi.playerOptions(token.value, {
      keyword: pickerKeyword.value,
      limit: 20,
    })
  } catch (e) {
    pickerOptions.value = []
    if (isAuthError(e)) {
      pickerVisible.value = false
      invalidMessage.value = errDetail(e, '快捷发薪链接已失效，请前往看板重新获取。')
    }
  } finally {
    pickerLoading.value = false
  }
}

async function chooseWechat() {
  const row = pickingRow.value
  if (!row || !token.value) return
  pickerSaving.value = true
  try {
    await quickSalaryApi.bind(token.value, row.user_id, null, 'wechat')
    row.salary_pay_method = 'wechat'
    row.salary_player_id = null
    row.salary_player_game_id = null
    syncSummaryMethod(row.user_id, 'wechat')
    pickerVisible.value = false
    ElMessage.success(`已把「${row.display_name}」设为微信转账`)
  } catch (e) {
    if (isAuthError(e)) {
      pickerVisible.value = false
      invalidMessage.value = errDetail(e, '快捷发薪链接已失效，请前往看板重新获取。')
    } else {
      ElMessage.error(errDetail(e, '设置失败'))
    }
  } finally {
    pickerSaving.value = false
  }
}

async function choosePlayer(player: PlayerOption) {
  const row = pickingRow.value
  if (!row || !token.value) return
  pickerSaving.value = true
  try {
    await quickSalaryApi.bind(token.value, row.user_id, player.id, 'deposit')
    row.salary_pay_method = 'deposit'
    row.salary_player_id = player.id
    row.salary_player_game_id = player.game_id
    syncSummaryMethod(row.user_id, 'deposit')
    pickerVisible.value = false
    ElMessage.success(`已把「${row.display_name}」的到账账户设为 ${player.game_id}`)
  } catch (e) {
    if (isAuthError(e)) {
      pickerVisible.value = false
      invalidMessage.value = errDetail(e, '快捷发薪链接已失效，请前往看板重新获取。')
    } else {
      ElMessage.error(errDetail(e, '绑定失败'))
    }
  } finally {
    pickerSaving.value = false
  }
}

async function payAndCopy() {
  if (!selected.value.length) {
    ElMessage.warning('没有需要发放的店员')
    return
  }
  if (selectedUnbound.value.length) {
    ElMessage.warning(
      `还有 ${selectedUnbound.value.length} 人未选择到账账户，请点对应行的「选择账户」：${selectedUnbound.value
        .map((r) => r.display_name)
        .join('、')}`,
    )
    return
  }

  const parts: string[] = []
  if (selectedWechat.value.length) {
    parts.push(
      `微信转账 ${selectedWechat.value.length} 人 ¥${formatCents(selectedWechatTotal.value)}`,
    )
  }
  if (selectedDeposit.value.length) {
    parts.push(
      `押金入账 ${selectedDeposit.value.length} 人 ¥${formatCents(selectedDepositTotal.value)}`,
    )
  }
  const extraHint = selectedWechat.value.length
    ? '微信转账仅在系统留痕记账，发完请根据下方工资单线下微信转账。'
    : '将直接加押金到各自绑定账户。'
  try {
    await ElMessageBox.confirm(
      `确认发放 ${selected.value.length} 人，共 ¥${formatCents(selectedTotal.value)}` +
        `（${parts.join('；')}）？${extraHint}`,
      '确认一键发薪',
      { type: 'warning', confirmButtonText: '发薪并复制', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  submitting.value = true
  try {
    const res = await quickSalaryApi.pay(token.value, {
      date_from: startText.value,
      date_to: endText.value,
      user_ids: selected.value.map((row) => row.user_id),
    })
    const paidText = payrollBundle.value.payroll
    const copied = paidText
      ? await copyPlainText(paidText, '发薪成功，工资单已自动复制')
      : false
    justPaidBanner.value = copied
      ? `已成功发放 ${res.lines.length} 人（¥${formatCents(res.total_cents)}），工资单已复制，可直接去微信群粘贴！`
      : `已成功发放 ${res.lines.length} 人（¥${formatCents(res.total_cents)}），请点击下方按钮复制工资单。`
    await load({ date_from: startText.value, date_to: endText.value })
  } catch (e) {
    if (isAuthError(e)) {
      invalidMessage.value = errDetail(e, '快捷发薪链接已失效，请前往看板重新获取。')
    } else {
      ElMessage.error(errDetail(e, '发放失败，请重试'))
    }
  } finally {
    submitting.value = false
  }
}

function copyPayroll() {
  if (!payrollBundle.value.payroll) return
  void copyPlainText(payrollBundle.value.payroll, '工资单已复制')
}

function copyIncome() {
  if (!payrollBundle.value.income) return
  void copyPlainText(payrollBundle.value.income, `已复制：${payrollBundle.value.income}`)
}

onMounted(() => {
  void load()
})
</script>

<template>
  <div class="qs-page">
    <div class="qs-container">
      <div v-if="invalidMessage" class="qs-card qs-invalid">
        <div class="qs-invalid-title">快捷发薪链接不可用</div>
        <div class="qs-invalid-desc">{{ invalidMessage }}</div>
      </div>

      <template v-else>
        <div class="qs-card qs-head">
          <div class="qs-brand-row">
            <div>
              <div class="qs-shop">{{ shopName || '快捷发薪' }} · 一键发薪</div>
              <div class="qs-meta">
                经办 {{ operatorName || '-' }}
                <template v-if="preview?.wage_date"> · 工资日 {{ preview.wage_date }}</template>
              </div>
            </div>
            <el-button size="small" :loading="loading" @click="load()">重新续接</el-button>
          </div>

          <div v-if="startText && endText" class="qs-period">
            <span>统计时段：{{ momentLabel(startText) }} ～ {{ momentLabel(endText) }}</span>
            <el-button link type="primary" size="small" @click="showTimeAdjust = !showTimeAdjust">
              {{ showTimeAdjust ? '收起' : '微调时间' }}
            </el-button>
          </div>

          <div v-if="showTimeAdjust" class="qs-adjust">
            <el-date-picker
              v-model="manualStart"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ss"
              format="MM-DD HH:mm:ss"
              placeholder="开始时间"
              style="width: 100%"
            />
            <el-date-picker
              v-model="manualEnd"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ss"
              format="MM-DD HH:mm:ss"
              placeholder="结束时间"
              style="width: 100%"
            />
            <el-button type="primary" size="small" :loading="loading" @click="applyManualRange">
              按此时段刷新
            </el-button>
          </div>

          <div v-if="handover?.summary" class="qs-handover" :class="{ warn: handover.overlap }">
            <span>{{ handover.summary }}</span>
            <el-button
              v-if="handover.overlap && handover.alt_end && handover.alt_label"
              link
              type="warning"
              size="small"
              @click="applyAltEnd"
            >
              {{ handover.alt_label }}
            </el-button>
          </div>
        </div>

        <div v-if="justPaidBanner" class="qs-success-banner">
          {{ justPaidBanner }}
        </div>

        <div v-loading="loading" class="qs-card">
          <div class="qs-section-head">
            <span class="qs-section-title">本时段工资明细</span>
            <span class="qs-section-sub">共 {{ rows.length }} 人</span>
          </div>

          <div v-if="!loading && !rows.length" class="qs-empty">
            当前时段暂无需要发放的工资
          </div>

          <div v-else class="qs-list">
            <div
              v-for="row in rows"
              :key="row.user_id"
              class="qs-item"
              :class="{ paid: row.paid }"
            >
              <el-checkbox v-model="row.checked" :disabled="row.paid" />
              <div class="qs-item-main">
                <div class="qs-item-name">{{ row.display_name }}</div>
                <div class="qs-item-sub">
                  <el-tag
                    v-if="(row.paid ? row.paid_method || row.salary_pay_method : row.salary_pay_method) === 'wechat'"
                    type="success"
                    size="small"
                    effect="plain"
                  >
                    微信转账
                  </el-tag>
                  <el-tag
                    v-else-if="row.salary_player_game_id"
                    size="small"
                    effect="plain"
                  >
                    押金 · {{ row.salary_player_game_id }}
                  </el-tag>
                  <el-tag v-else type="warning" size="small" effect="plain">
                    未选账户
                  </el-tag>
                  <el-button
                    v-if="!row.paid"
                    link
                    type="primary"
                    size="small"
                    @click="openPicker(row)"
                  >
                    {{ row.salary_pay_method === 'wechat' || row.salary_player_id ? '修改' : '选择账户' }}
                  </el-button>
                  <span v-else class="qs-paid-label">已发</span>
                </div>
              </div>
              <div class="qs-item-amount">¥{{ formatCents(row.amount_cents) }}</div>
            </div>
          </div>

          <div class="qs-action-box">
            <template v-if="unpaid.length">
              <div class="qs-summary-line">
                已选 {{ selected.length }} 人 · 合计 <b>¥{{ formatCents(selectedTotal) }}</b>
                <template v-if="selectedWechat.length || selectedDeposit.length">
                  <span class="qs-split">
                    （<template v-if="selectedWechat.length">微信 ¥{{ formatCents(selectedWechatTotal) }}</template>
                    <template v-if="selectedWechat.length && selectedDeposit.length"> ｜ </template>
                    <template v-if="selectedDeposit.length">押金 ¥{{ formatCents(selectedDepositTotal) }}</template>）
                  </span>
                </template>
              </div>
              <el-button
                type="primary"
                size="large"
                class="qs-main-btn"
                :disabled="!selected.length"
                :loading="submitting"
                @click="payAndCopy"
              >
                一键发薪并复制工资单
              </el-button>
            </template>
            <div v-else-if="rows.length" class="qs-all-paid">
              本时段工资已全部发放，可直接复制下方工资单
            </div>
          </div>
        </div>

        <div v-if="payrollBundle.payroll" class="qs-card">
          <div class="qs-section-head">
            <span class="qs-section-title">差额与工资单</span>
          </div>
          <pre class="qs-preview-text">{{ payrollBundle.payroll }}</pre>
          <div class="qs-copy-grid">
            <el-button type="primary" size="large" @click="copyPayroll">复制工资单</el-button>
            <el-button size="large" @click="copyIncome">复制频道收入</el-button>
          </div>
        </div>
      </template>
    </div>

    <el-dialog
      v-model="pickerVisible"
      :title="`选择到账账户${pickingRow ? ' · ' + pickingRow.display_name : ''}`"
      width="92%"
      style="max-width: 420px"
    >
      <div v-loading="pickerSaving">
        <el-input
          v-model="pickerKeyword"
          placeholder="搜索游戏名绑定押金账户"
          clearable
          @input="searchPlayers"
        />
        <div class="qs-picker-wechat" @click="chooseWechat">
          <span class="qs-picker-wechat-title">微信转账</span>
          <span class="qs-picker-sub">线下微信发薪，不入玩家押金</span>
        </div>
        <div v-loading="pickerLoading" class="qs-picker-list">
          <div
            v-for="p in pickerOptions"
            :key="p.id"
            class="qs-picker-item"
            @click="choosePlayer(p)"
          >
            <span class="qs-picker-name">{{ p.game_id }}</span>
            <span class="qs-picker-sub">余 ¥{{ formatCents(p.balance_cents) }}</span>
          </div>
          <div v-if="!pickerLoading && !pickerOptions.length" class="qs-picker-empty">
            没有匹配玩家
          </div>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.qs-page {
  min-height: 100vh;
  background: var(--app-bg-page, #f5f3ee);
  padding: 14px 12px 28px;
  box-sizing: border-box;
}

.qs-container {
  max-width: 520px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.qs-card {
  background: var(--app-bg-panel, #fff);
  border: 1px solid var(--app-border, #e5e0d5);
  border-radius: 14px;
  padding: 14px;
}

.qs-invalid {
  margin-top: 64px;
  text-align: center;
  padding: 32px 20px;
}

.qs-invalid-title {
  font-size: 17px;
  font-weight: 600;
  color: var(--app-text, #2c2822);
  margin-bottom: 8px;
}

.qs-invalid-desc {
  font-size: 13px;
  color: var(--app-text-muted, #7a7266);
  line-height: 1.6;
}

.qs-brand-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.qs-shop {
  font-size: 18px;
  font-weight: 700;
  color: var(--app-text, #2c2822);
}

.qs-meta {
  margin-top: 2px;
  font-size: 12px;
  color: var(--app-text-muted, #7a7266);
}

.qs-period {
  margin-top: 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  color: var(--app-text, #2c2822);
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--app-bg-subtle, #f7f4ee);
}

.qs-adjust {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qs-handover {
  margin-top: 8px;
  font-size: 12px;
  line-height: 1.5;
  padding: 8px 10px;
  border-radius: 8px;
  color: #1f6b5c;
  background: #edf7f4;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.qs-handover.warn {
  color: #8a5308;
  background: #fff6e5;
}

.qs-success-banner {
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 13px;
  font-weight: 500;
  color: #176642;
  background: #e9f7ef;
  border: 1px solid #b8e4cb;
  line-height: 1.5;
}

.qs-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 10px;
}

.qs-section-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text, #2c2822);
}

.qs-section-sub {
  font-size: 12px;
  color: var(--app-text-muted, #7a7266);
}

.qs-empty {
  text-align: center;
  padding: 18px 0;
  font-size: 13px;
  color: var(--app-text-muted, #7a7266);
}

.qs-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qs-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--app-border, #e5e0d5);
  background: var(--app-bg-subtle, #faf8f4);
}

.qs-item.paid {
  opacity: 0.72;
}

.qs-item-main {
  flex: 1;
  min-width: 0;
}

.qs-item-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--app-text, #2c2822);
}

.qs-item-sub {
  margin-top: 3px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.qs-paid-label {
  font-size: 11px;
  color: var(--el-color-success);
  font-weight: 500;
}

.qs-item-amount {
  font-size: 16px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--app-text, #2c2822);
}

.qs-action-box {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.qs-summary-line {
  font-size: 13px;
  color: var(--app-text, #2c2822);
  text-align: center;
}

.qs-split {
  font-size: 12px;
  color: var(--app-text-muted, #7a7266);
}

.qs-main-btn {
  width: 100%;
  font-weight: 600;
}

.qs-all-paid {
  text-align: center;
  padding: 8px 10px;
  border-radius: 8px;
  font-size: 13px;
  color: #176642;
  background: #e9f7ef;
}

.qs-preview-text {
  margin: 0;
  padding: 12px;
  border-radius: 10px;
  background: var(--app-bg-subtle, #f7f4ee);
  border: 1px solid var(--app-border, #e5e0d5);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--app-text, #2c2822);
}

.qs-copy-grid {
  margin-top: 10px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.qs-copy-grid :deep(.el-button + .el-button) {
  margin-left: 0;
}

.qs-picker-wechat {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px dashed var(--el-color-success);
  background: var(--el-color-success-light-9);
  cursor: pointer;
}

.qs-picker-wechat-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--el-color-success-dark-2);
}

.qs-picker-list {
  margin-top: 10px;
  max-height: 260px;
  overflow: auto;
}

.qs-picker-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px;
  border-radius: 8px;
  cursor: pointer;
}

.qs-picker-item:hover,
.qs-picker-item:active {
  background: var(--app-bg-subtle, #f7f4ee);
}

.qs-picker-name {
  font-size: 14px;
  color: var(--app-text, #2c2822);
}

.qs-picker-sub {
  font-size: 12px;
  color: var(--app-text-muted, #7a7266);
}

.qs-picker-empty {
  text-align: center;
  padding: 16px 0;
  font-size: 12px;
  color: var(--app-text-muted, #7a7266);
}
</style>
