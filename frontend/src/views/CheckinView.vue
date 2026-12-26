<template>
  <div class="page checkin-view">
    <div class="page-head">
      <el-button link @click="router.push({ name: 'tools' })">← 返回小工具</el-button>
      <span class="page-title">频道签到活动</span>
      <span class="page-sub">
        玩家库打上「签到」标记即参与（专属茶水与免茶水玩家不可参与），从报名当天起算，达标自动加现金押金并记频道支出
      </span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="loadAll">刷新</el-button>
      <el-button
        v-if="auth.isAdmin"
        type="primary"
        size="small"
        :icon="Setting"
        @click="openConfig"
      >
        活动设置
      </el-button>
    </div>

    <!-- 顶部统计卡 -->
    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-top">
          <span class="kpi-label">活动状态</span>
          <el-tag :type="config.enabled ? 'success' : 'info'" size="small">
            {{ config.enabled ? '进行中' : '未开启' }}
          </el-tag>
        </div>
        <b class="kpi-val">{{ milestoneSummary }}</b>
        <small class="kpi-sub">
          已报名 {{ stats.enrolled_count }} 人 · 发奖号：{{
            config.reward_operator?.display_name || '未设置'
          }}
        </small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">今日已打卡</span>
        <b class="kpi-val mono">{{ stats.today_checked_in_count }} 人</b>
        <small class="kpi-sub">在已报名玩家中实时统计</small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">连续打卡进行中</span>
        <b class="kpi-val mono">{{ stats.active_streak_count }} 人</b>
        <small class="kpi-sub">今日或昨日有打卡且未断签</small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">累计自动发奖</span>
        <b class="kpi-val mono diff-out">¥{{ formatCents(stats.total_reward_cents) }}</b>
        <small class="kpi-sub">共发放 {{ stats.total_reward_count }} 人次（已同步记频道支出）</small>
      </div>
    </section>

    <!-- 达标发奖群播报卡片（支持按日期 / 全部发过奖两种播报一键复制发微信群） -->
    <section class="panel broadcast-panel">
      <div class="broadcast-head">
        <div class="bh-left">
          <span class="section-title">达标发奖群播报</span>
          <div class="pos-seg" role="tablist" aria-label="播报范围">
            <button
              type="button"
              class="pos-seg-btn"
              :class="{ active: broadcastMode === 'day' }"
              @click="switchBroadcastMode('day')"
            >
              按日期
            </button>
            <button
              type="button"
              class="pos-seg-btn"
              :class="{ active: broadcastMode === 'all' }"
              @click="switchBroadcastMode('all')"
            >
              全部发奖
            </button>
          </div>
          <el-date-picker
            v-if="broadcastMode === 'day'"
            v-model="broadcastDate"
            type="date"
            value-format="YYYY-MM-DD"
            format="MM-DD"
            :clearable="false"
            size="small"
            style="width: 120px"
            @change="loadBroadcastRewards"
          />
          <el-tag
            v-if="activeBroadcastRewards.length"
            type="success"
            size="small"
            effect="light"
          >
            {{
              broadcastMode === 'all'
                ? `共 ${activeBroadcastRewards.length} 人次 · ¥${formatYuanShort(allBroadcastTotalCents)}`
                : `${activeBroadcastRewards.length} 人达标`
            }}
          </el-tag>
          <span v-else class="muted small">
            {{ broadcastMode === 'all' ? '暂无发奖记录' : '当日暂无达标发奖玩家' }}
          </span>
        </div>
        <el-button
          type="primary"
          size="small"
          :loading="broadcastLoading"
          :disabled="!activeBroadcastRewards.length"
          @click="copyBroadcast"
        >
          一键复制群播报
        </el-button>
      </div>

      <div v-if="activeBroadcastRewards.length" class="broadcast-body">
        <pre class="broadcast-preview">{{ broadcastText }}</pre>
      </div>
    </section>

    <!-- 标签切换 -->
    <section class="panel main-panel">
      <div class="tab-bar">
        <div class="pos-seg" role="tablist">
          <button
            type="button"
            class="pos-seg-btn"
            :class="{ active: activeTab === 'board' }"
            @click="activeTab = 'board'"
          >
            已报名进度榜（{{ leaderboard.length }}）
          </button>
          <button
            type="button"
            class="pos-seg-btn"
            :class="{ active: activeTab === 'rewards' }"
            @click="switchToRewards"
          >
            全部发奖记录（{{ stats.total_reward_count }}）
          </button>
        </div>
        <div class="spacer"></div>
        <el-input
          v-if="activeTab === 'board'"
          v-model="keyword"
          placeholder="搜索已报名玩家 ID…"
          clearable
          style="width: 220px"
          @input="onSearch"
          @clear="loadOverview"
        />
      </div>

      <template v-if="activeTab === 'board'">
        <el-table
          v-loading="loading"
          :data="leaderboard"
          empty-text="暂无已报名玩家，请在「玩家库」操作菜单给玩家点「加入签到活动」"
        >
          <el-table-column label="玩家 ID" min-width="170">
            <template #default="{ row }">
              <b>{{ row.game_id }}</b>
            </template>
          </el-table-column>
          <el-table-column label="报名日期" width="118">
            <template #default="{ row }">
              <span class="mono muted small">{{ row.enrolled_on }}</span>
            </template>
          </el-table-column>
          <el-table-column label="当前连续天数" width="150">
            <template #default="{ row }">
              <b class="mono streak-num">{{ row.current_streak }}</b>
              <span class="muted small"> / {{ row.cycle_days }} 天</span>
            </template>
          </el-table-column>
          <el-table-column label="今日状态" width="136">
            <template #default="{ row }">
              <el-tag v-if="row.cycle_completed_today" type="success" size="small" effect="dark">
                本轮满 {{ row.cycle_days }} 天
              </el-tag>
              <el-tag v-else-if="row.checked_in_today" type="success" size="small" effect="light">
                今日已打卡
              </el-tag>
              <el-tag v-else-if="row.current_streak > 0" type="warning" size="small" effect="light">
                今日待打卡
              </el-tag>
              <span v-else class="muted small">待开始 / 断签</span>
            </template>
          </el-table-column>
          <el-table-column label="下一档奖励" min-width="180">
            <template #default="{ row }">
              <template v-if="row.cycle_completed_today">
                <span class="muted small">明日自动开启新一轮</span>
              </template>
              <template v-else-if="row.next_milestone">
                还差 <b>{{ row.next_milestone.remaining_days }}</b> 天 → 送
                <b class="mono">¥{{ formatYuanShort(row.next_milestone.reward_cents) }}</b>
              </template>
              <span v-else class="muted small">-</span>
            </template>
          </el-table-column>
          <el-table-column label="累计打卡" width="96" align="right">
            <template #default="{ row }">
              <span class="mono">{{ row.total_checkin_days }} 天</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="164" align="right">
            <template #default="{ row }">
              <el-button
                v-if="auth.isAdmin"
                link
                type="primary"
                size="small"
                @click="openManualCheckin(row)"
              >
                手动打卡
              </el-button>
              <el-button link type="danger" size="small" @click="unenrollPlayer(row)">
                取消资格
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </template>

      <template v-else>
        <el-table
          v-loading="rewardsLoading"
          :data="rewards"
          empty-text="暂无自动发奖记录"
        >
          <el-table-column label="达标日期" width="116">
            <template #default="{ row }">
              <span class="mono">{{ row.achieved_on }}</span>
            </template>
          </el-table-column>
          <el-table-column label="玩家 ID" min-width="150">
            <template #default="{ row }">
              <b>{{ row.game_id }}</b>
            </template>
          </el-table-column>
          <el-table-column label="达成档位" width="120">
            <template #default="{ row }">
              <el-tag type="success" size="small" effect="plain">
                连续 {{ row.milestone_days }} 天
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="自动奖励" width="110" align="right">
            <template #default="{ row }">
              <b class="mono diff-in">+¥{{ formatCents(row.reward_cents) }}</b>
            </template>
          </el-table-column>
          <el-table-column label="发奖账号" width="118">
            <template #default="{ row }">
              <span>{{ row.operator?.display_name || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="发放时间" width="136">
            <template #default="{ row }">
              <span class="muted small">{{ formatShort(row.created_at) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="84" align="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="copySingleReward(row)">
                复制
              </el-button>
            </template>
          </el-table-column>
        </el-table>

        <div v-if="rewardsTotal > rewardsPageSize" class="pager-wrap">
          <el-pagination
            v-model:current-page="rewardsPage"
            :page-size="rewardsPageSize"
            :total="rewardsTotal"
            layout="prev, pager, next"
            small
            @current-change="loadRewards"
          />
        </div>
      </template>
    </section>

    <!-- 管理员手动打卡 / 补卡弹窗 -->
    <el-dialog
      v-model="manualVisible"
      :title="manualTarget ? `手动打卡 · ${manualTarget.game_id}` : '手动打卡'"
      width="420px"
      :close-on-click-modal="false"
    >
      <el-form label-width="84px">
        <el-form-item label="玩家 ID">
          <b>{{ manualTarget?.game_id }}</b>
          <span v-if="manualTarget" class="muted small" style="margin-left: 8px">
            报名日 {{ manualTarget.enrolled_on }}
          </span>
        </el-form-item>
        <el-form-item label="打卡日期">
          <el-date-picker
            v-model="manualForm.checked_on"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            :disabled-date="disableManualDate"
            style="width: 100%"
          />
          <div class="muted small form-hint">
            默认今天；也可补选报名日起至今天内未打卡的日期。如达标将自动发奖并记频道支出。
          </div>
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="manualForm.note"
            maxlength="100"
            clearable
            placeholder="可选，如：换号来玩"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="manualVisible = false">取消</el-button>
        <el-button type="primary" :loading="manualSaving" @click="submitManualCheckin">
          确认打卡
        </el-button>
      </template>
    </el-dialog>

    <!-- 管理员活动配置弹窗（已移除全局开始日期，统一按每位玩家报名日起算） -->
    <el-dialog
      v-model="configVisible"
      title="频道签到活动设置"
      width="500px"
      :close-on-click-modal="false"
    >
      <el-form label-width="108px">
        <el-form-item label="开启活动">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <el-form-item label="发奖操作账号">
          <el-select v-model="form.reward_operator_id" style="width: 100%" placeholder="选择账号">
            <el-option
              v-for="op in operators"
              :key="op.id"
              :label="`${op.display_name} (${op.username})${op.can_pay_salary ? ' · 发工资号' : ''}`"
              :value="op.id"
            />
          </el-select>
          <div class="muted small form-hint">
            自动加押金与频道支出记在该账号名下，且不计入看板应交差额
          </div>
        </el-form-item>
        <el-form-item label="奖励档位">
          <div class="tiers-box">
            <div v-for="(tier, idx) in form.milestones" :key="idx" class="tier-row">
              <span>连续</span>
              <el-input-number v-model="tier.days" :min="1" :max="365" size="small" style="width: 96px" />
              <span>天，送 ¥</span>
              <el-input v-model="tier.yuan" size="small" style="width: 90px" placeholder="28" />
              <el-button
                v-if="form.milestones.length > 1"
                link
                type="danger"
                size="small"
                @click="form.milestones.splice(idx, 1)"
              >
                删
              </el-button>
            </div>
            <el-button link type="primary" size="small" @click="addTier">+ 添加一档</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="configVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveConfig">保存设置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Setting } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { checkinApi, playerApi } from '@/api'
import type {
  CheckinConfig,
  CheckinLeaderboardRow,
  CheckinOperatorOption,
  CheckinRewardRow,
} from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { formatShort, todayText } from '@/utils/datetime'
import { formatCents, parseYuan } from '@/utils/money'

const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const activeTab = ref<'board' | 'rewards'>('board')
const keyword = ref('')
let searchTimer: number | null = null

const config = ref<CheckinConfig>({
  enabled: false,
  start_date: todayText(),
  reward_operator_id: null,
  reward_operator: null,
  milestones: [
    { days: 10, reward_cents: 2800 },
    { days: 20, reward_cents: 3800 },
  ],
  cycle_days: 20,
  updated_by: null,
  updated_at: null,
})
const operators = ref<CheckinOperatorOption[]>([])
const stats = ref({
  enrolled_count: 0,
  today_checked_in_count: 0,
  active_streak_count: 0,
  total_reward_count: 0,
  total_reward_cents: 0,
})
const leaderboard = ref<CheckinLeaderboardRow[]>([])

const broadcastMode = ref<'day' | 'all'>('day')
const broadcastLoading = ref(false)
const broadcastDate = ref(todayText())
const broadcastRewards = ref<CheckinRewardRow[]>([])
const allBroadcastRewards = ref<CheckinRewardRow[]>([])

const rewardsLoading = ref(false)
const rewards = ref<CheckinRewardRow[]>([])
const rewardsTotal = ref(0)
const rewardsPage = ref(1)
const rewardsPageSize = 30

const configVisible = ref(false)
const saving = ref(false)
const form = reactive({
  enabled: false,
  reward_operator_id: null as number | null,
  milestones: [] as { days: number; yuan: string }[],
})

const manualVisible = ref(false)
const manualSaving = ref(false)
const manualTarget = ref<CheckinLeaderboardRow | null>(null)
const manualForm = reactive({
  checked_on: todayText(),
  note: '',
})

function openManualCheckin(row: CheckinLeaderboardRow) {
  manualTarget.value = row
  manualForm.checked_on = todayText()
  manualForm.note = ''
  manualVisible.value = true
}

function disableManualDate(dateObj: Date): boolean {
  const y = dateObj.getFullYear()
  const m = String(dateObj.getMonth() + 1).padStart(2, '0')
  const d = String(dateObj.getDate()).padStart(2, '0')
  const dayStr = `${y}-${m}-${d}`
  if (dayStr > todayText()) return true
  if (manualTarget.value?.enrolled_on && dayStr < manualTarget.value.enrolled_on) return true
  return false
}

async function submitManualCheckin() {
  if (!manualTarget.value) return
  if (!manualForm.checked_on) {
    ElMessage.warning('请选择打卡日期')
    return
  }
  manualSaving.value = true
  try {
    const res = await checkinApi.manualCheckin({
      player_id: manualTarget.value.player_id,
      checked_on: manualForm.checked_on,
      note: manualForm.note.trim(),
    })
    if (res.granted_rewards && res.granted_rewards.length) {
      const rewardText = res.granted_rewards
        .map((r) => `连续${r.milestone_days}天 ¥${formatYuanShort(r.reward_cents)}`)
        .join('、')
      ElMessage.success(
        `已为「${res.game_id}」打卡 ${res.checked_on}，并自动发放奖励：${rewardText}`,
      )
    } else {
      ElMessage.success(`已为「${res.game_id}」手动打卡 ${res.checked_on}`)
    }
    manualVisible.value = false
    await loadAll()
  } finally {
    manualSaving.value = false
  }
}

function formatYuanShort(cents: number): string {
  return (cents / 100).toFixed(2).replace(/\.00$/, '').replace(/(\.\d)0$/, '$1')
}

function dayLabel(dayStr: string): string {
  const parts = dayStr.split('-')
  if (parts.length !== 3) return dayStr
  return `${Number(parts[1])}月${Number(parts[2])}日`
}

const milestoneSummary = computed(() =>
  config.value.milestones
    .map((m) => `${m.days}天¥${formatYuanShort(m.reward_cents)}`)
    .join(' / '),
)

const activeBroadcastRewards = computed(() =>
  broadcastMode.value === 'all' ? allBroadcastRewards.value : broadcastRewards.value,
)

const allBroadcastTotalCents = computed(() =>
  allBroadcastRewards.value.reduce((sum, r) => sum + Number(r.reward_cents || 0), 0),
)

const broadcastText = computed(() => {
  const list = activeBroadcastRewards.value
  if (!list.length) return ''
  if (broadcastMode.value === 'all') {
    return list
      .map(
        (r) =>
          `🎉 恭喜【${r.game_id}】达成频道连续签到 ${r.milestone_days} 天，奖励押金 +¥${formatYuanShort(r.reward_cents)} 已自动到账！`,
      )
      .join('\n')
  }
  const lines = [
    `🎉【${dayLabel(broadcastDate.value)} · 频道签到发奖播报】🎉`,
    '恭喜以下玩家达成连续签到奖励，押金已自动到账：',
    ...list.map(
      (r) => `· ${r.game_id}　连续${r.milestone_days}天　+¥${formatYuanShort(r.reward_cents)}`,
    ),
  ]
  return lines.join('\n')
})

async function copyText(text: string, okMsg: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(okMsg)
  } catch {
    ElMessage.warning('浏览器不支持自动复制，请手动复制')
  }
}

async function copyBroadcast() {
  if (!broadcastText.value) return
  await copyText(
    broadcastText.value,
    broadcastMode.value === 'all' ? '已复制全部签到发奖群播报' : '已复制当日签到发奖群播报',
  )
}

async function copySingleReward(row: CheckinRewardRow) {
  const text = `🎉 恭喜【${row.game_id}】达成频道连续签到 ${row.milestone_days} 天，奖励押金 +¥${formatYuanShort(row.reward_cents)} 已自动到账！`
  await copyText(text, `已复制 ${row.game_id} 的达标播报`)
}

async function loadOverview() {
  loading.value = true
  try {
    const res = await checkinApi.overview(keyword.value.trim())
    config.value = res.config
    operators.value = res.operators
    stats.value = res.stats
    leaderboard.value = res.leaderboard
    if (broadcastDate.value === todayText()) {
      broadcastRewards.value = res.today_rewards || []
    }
  } finally {
    loading.value = false
  }
}

async function loadBroadcastRewards() {
  broadcastLoading.value = true
  try {
    const res = await checkinApi.rewards({
      achieved_on: broadcastDate.value,
      page: 1,
      page_size: 100,
    })
    broadcastRewards.value = res.items
  } finally {
    broadcastLoading.value = false
  }
}

async function loadAllBroadcastRewards() {
  broadcastLoading.value = true
  try {
    const all: CheckinRewardRow[] = []
    let page = 1
    let total = 0
    do {
      const res = await checkinApi.rewards({ page, page_size: 100 })
      all.push(...res.items)
      total = res.total
      if (!res.items.length) break
      page += 1
    } while (all.length < total && page <= 20)
    allBroadcastRewards.value = all
  } finally {
    broadcastLoading.value = false
  }
}

function switchBroadcastMode(mode: 'day' | 'all') {
  broadcastMode.value = mode
  if (mode === 'all') {
    void loadAllBroadcastRewards()
  }
}

async function loadRewards() {
  rewardsLoading.value = true
  try {
    const res = await checkinApi.rewards({
      page: rewardsPage.value,
      page_size: rewardsPageSize,
    })
    rewards.value = res.items
    rewardsTotal.value = res.total
  } finally {
    rewardsLoading.value = false
  }
}

async function loadAll() {
  await Promise.all([
    loadOverview(),
    broadcastMode.value === 'all'
      ? loadAllBroadcastRewards()
      : broadcastDate.value !== todayText()
        ? loadBroadcastRewards()
        : Promise.resolve(),
    activeTab.value === 'rewards' ? loadRewards() : Promise.resolve(),
  ])
}

function onSearch() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    void loadOverview()
  }, 220)
}

function switchToRewards() {
  activeTab.value = 'rewards'
  void loadRewards()
}

async function unenrollPlayer(row: CheckinLeaderboardRow) {
  try {
    await ElMessageBox.confirm(
      `确认取消「${row.game_id}」的签到活动资格？取消后将停止统计打卡与自动发奖（已发奖励不受影响）。`,
      '取消签到资格',
      { type: 'warning', confirmButtonText: '确认取消', cancelButtonText: '保留' },
    )
  } catch {
    return
  }
  await playerApi.update(row.player_id, { checkin_enrolled: false })
  ElMessage.success(`已取消「${row.game_id}」的签到资格`)
  await loadOverview()
}

function openConfig() {
  form.enabled = config.value.enabled
  form.reward_operator_id = config.value.reward_operator_id
  form.milestones = config.value.milestones.map((m) => ({
    days: m.days,
    yuan: formatYuanShort(m.reward_cents),
  }))
  configVisible.value = true
}

function addTier() {
  const lastDays = form.milestones.length
    ? form.milestones[form.milestones.length - 1].days
    : 0
  form.milestones.push({ days: Math.min(365, lastDays + 10), yuan: '38' })
}

async function saveConfig() {
  const milestones: { days: number; reward_cents: number }[] = []
  for (const tier of form.milestones) {
    const cents = parseYuan(tier.yuan)
    if (!tier.days || tier.days < 1 || cents === null || cents <= 0) {
      ElMessage.warning('请检查奖励档位的天数和金额（金额需大于 0）')
      return
    }
    milestones.push({ days: tier.days, reward_cents: cents })
  }
  saving.value = true
  try {
    await checkinApi.updateConfig({
      enabled: form.enabled,
      reward_operator_id: form.reward_operator_id,
      milestones,
    })
    ElMessage.success('频道签到活动设置已保存')
    configVisible.value = false
    await loadOverview()
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void loadOverview()
})
</script>

<style scoped>
.checkin-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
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
}

.kpi-label {
  font-size: 12.5px;
  color: var(--app-text-muted);
}

.kpi-val {
  font-size: 20px;
  line-height: 1.3;
}

.kpi-sub {
  font-size: 12px;
  color: var(--app-text-muted);
}

.broadcast-panel {
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.broadcast-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
}

.bh-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.broadcast-body {
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.broadcast-preview {
  margin: 0;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.main-panel {
  padding: 14px 16px;
}

.tab-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.streak-num {
  font-size: 16px;
  color: var(--el-color-primary);
}

.pager-wrap {
  display: flex;
  justify-content: center;
  margin-top: 12px;
}

.form-hint {
  margin-top: 4px;
  line-height: 1.4;
}

.tiers-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.tier-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

@media (max-width: 900px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .kpi-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
