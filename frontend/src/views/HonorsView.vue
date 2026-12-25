<template>
  <div class="page honors-view">
    <div class="page-head">
      <el-button link @click="router.push({ name: 'tools' })">← 返回小工具</el-button>
      <span class="page-title">荣誉榜</span>
      <span class="page-sub">
        {{ scoreName }} · 初始 {{ config.base_score }}，胜 +{{ config.win_delta }} / 负 -{{ config.loss_delta }}（含纯清包局与免茶水玩家，自动排除发包与撤回场次）
      </span>
      <div class="spacer"></div>
      <el-button size="small" :disabled="!board.items.length" @click="openBroadcast">
        复制群播报
      </el-button>
      <el-button size="small" :loading="loading" @click="loadBoard">刷新</el-button>
      <el-button
        v-if="auth.isAdmin"
        type="primary"
        size="small"
        :icon="Setting"
        @click="openConfig"
      >
        榜单设置
      </el-button>
    </div>

    <!-- 顶部 KPI -->
    <section class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-top">
          <span class="kpi-label">荣誉榜状态</span>
          <div class="tag-group">
            <el-tag :type="config.enabled ? 'success' : 'info'" size="small">
              玩家端{{ config.enabled ? '已开' : '未开' }}
            </el-tag>
            <el-tag :type="config.public_enabled && config.enabled ? 'warning' : 'info'" size="small">
              官网{{ config.public_enabled && config.enabled ? '公开' : '隐藏' }}
            </el-tag>
          </div>
        </div>
        <b class="kpi-val">{{ scoreName }}</b>
        <small class="kpi-sub">
          满 {{ config.min_games }} 局正式定级{{
            config.season_start_date ? ` · 赛季起算 ${config.season_start_date}` : ' · 累计全历史'
          }}
        </small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">正式上榜人数</span>
        <b class="kpi-val mono">{{ board.total_ranked }} 人</b>
        <small class="kpi-sub">另有 {{ board.total_unranked }} 人定级中</small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">统计周期</span>
        <b class="kpi-val">{{ periodShortLabel }}</b>
        <small class="kpi-sub">有效清包对局 {{ board.total_sessions }} 场</small>
      </div>

      <div class="kpi-card kpi-leader">
        <span class="kpi-label">当前榜首</span>
        <div v-if="leader" class="leader-row">
          <img
            v-if="leader.tier_icon"
            :src="leader.tier_icon"
            :alt="leader.tier_label"
            class="leader-badge"
          />
          <div class="leader-meta">
            <b class="leader-name">{{ leader.game_id }}</b>
            <small class="mono">{{ leader.score }} 分 · {{ leader.wins }}胜{{ leader.losses }}负（{{ leader.win_rate.toFixed(1) }}%）</small>
          </div>
        </div>
        <template v-else>
          <b class="kpi-val muted">虚位以待</b>
          <small class="kpi-sub">满 {{ config.min_games }} 局即可登榜</small>
        </template>
      </div>
    </section>

    <!-- 5 档马匹筛选条 -->
    <section class="tier-strip">
      <button
        type="button"
        class="tier-chip all"
        :class="{ active: selectedTier === '' }"
        @click="selectTier('')"
      >
        <div class="tc-info">
          <b>全部</b>
          <span class="mono">{{ board.total_players }} 人</span>
        </div>
      </button>

      <button
        v-for="t in board.tiers"
        :key="t.key"
        type="button"
        class="tier-chip"
        :class="[`t-${t.key}`, { active: selectedTier === t.key }]"
        @click="selectTier(t.key)"
      >
        <img :src="t.icon" :alt="t.label" class="tc-icon" />
        <div class="tc-info">
          <b>{{ t.label }}</b>
          <span class="mono">{{ board.tier_counts[t.key] || 0 }} 人 · {{ t.range_text }}</span>
        </div>
      </button>

      <button
        type="button"
        class="tier-chip t-unranked"
        :class="{ active: selectedTier === 'unranked' }"
        @click="selectTier('unranked')"
      >
        <div class="tc-info">
          <b>定级中</b>
          <span class="mono">{{ board.tier_counts.unranked || 0 }} 人 · &lt; {{ config.min_games }} 局</span>
        </div>
      </button>
    </section>

    <!-- 主面板 -->
    <section class="panel main-panel">
      <div class="toolbar">
        <div class="pos-seg" role="tablist" aria-label="统计周期">
          <button
            v-for="opt in periodOptions"
            :key="opt.value"
            type="button"
            class="pos-seg-btn"
            :class="{ active: period === opt.value }"
            @click="switchPeriod(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>

        <el-date-picker
          v-if="period === 'custom'"
          v-model="customRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          format="MM-DD"
          range-separator="至"
          start-placeholder="开始"
          end-placeholder="结束"
          size="small"
          style="width: 220px"
          @change="loadBoard"
        />

        <div class="pos-seg" role="tablist" aria-label="排序维度">
          <button
            v-for="s in sortOptions"
            :key="s.value"
            type="button"
            class="pos-seg-btn"
            :class="{ active: sortBy === s.value }"
            @click="switchSort(s.value)"
          >
            {{ s.value === 'score' ? scoreName : s.label }}
          </button>
        </div>

        <div class="spacer"></div>

        <el-input
          v-model="keyword"
          placeholder="搜索游戏 ID…"
          clearable
          size="small"
          style="width: 200px"
          @input="onSearchInput"
          @clear="loadBoard"
        />
      </div>

      <!-- 正式上榜 -->
      <template v-if="selectedTier !== 'unranked'">
        <div v-if="!board.items.length && !loading" class="empty-wrap">
          <el-empty description="当前筛选下暂无正式上榜玩家（打满定级场次后自动上榜）" :image-size="72" />
        </div>
        <el-table v-else v-loading="loading" :data="board.items" row-key="player_id">
          <el-table-column label="排名" width="76" align="center">
            <template #default="{ row }">
              <span class="rank-badge mono" :class="rankClass(row.rank)">
                {{ row.rank }}
              </span>
            </template>
          </el-table-column>

          <el-table-column label="称号" width="144">
            <template #default="{ row }">
              <div class="badge-cell">
                <img v-if="row.tier_icon" :src="row.tier_icon" :alt="row.tier_label" class="row-horse-img" />
                <span class="tier-text" :style="{ color: row.tier_color }">{{ row.tier_label }}</span>
              </div>
            </template>
          </el-table-column>

          <el-table-column label="玩家 ID" min-width="170">
            <template #default="{ row }">
              <b class="player-id-text">{{ row.game_id }}</b>
            </template>
          </el-table-column>

          <el-table-column :label="scoreName" width="110" align="right">
            <template #default="{ row }">
              <b class="mono score-num">{{ row.score }}</b>
            </template>
          </el-table-column>

          <el-table-column label="战绩（胜/负）" width="126" align="center">
            <template #default="{ row }">
              <span class="mono">
                <span class="win-num">{{ row.wins }}</span> /
                <span class="loss-num">{{ row.losses }}</span>
              </span>
            </template>
          </el-table-column>

          <el-table-column label="净胜" width="84" align="right">
            <template #default="{ row }">
              <span class="mono" :class="row.net_wins > 0 ? 'win-num' : row.net_wins < 0 ? 'loss-num' : 'muted'">
                {{ row.net_wins > 0 ? `+${row.net_wins}` : row.net_wins }}
              </span>
            </template>
          </el-table-column>

          <el-table-column label="胜率" width="96" align="right">
            <template #default="{ row }">
              <b class="mono">{{ row.win_rate.toFixed(1) }}%</b>
            </template>
          </el-table-column>

          <el-table-column label="连胜 / 连败" width="110" align="center">
            <template #default="{ row }">
              <el-tag v-if="row.current_streak >= 2" type="success" size="small" effect="light">
                {{ row.current_streak }} 连胜
              </el-tag>
              <el-tag v-else-if="row.current_streak <= -2" type="danger" size="small" effect="light">
                {{ Math.abs(row.current_streak) }} 连败
              </el-tag>
              <span v-else class="muted small">
                {{ row.current_streak === 1 ? '1 胜' : row.current_streak === -1 ? '1 负' : '-' }}
              </span>
            </template>
          </el-table-column>

          <el-table-column label="最高连胜" width="92" align="right">
            <template #default="{ row }">
              <span class="mono muted">{{ row.max_win_streak }} 场</span>
            </template>
          </el-table-column>
        </el-table>
      </template>

      <!-- 定级中 -->
      <div
        v-if="board.unranked_items.length && (selectedTier === '' || selectedTier === 'unranked')"
        class="unranked-section"
      >
        <div class="sub-head">
          <span>定级中（{{ board.unranked_items.length }} 人 · 满 {{ config.min_games }} 局正式上榜）</span>
        </div>
        <div class="unranked-grid">
          <div v-for="u in board.unranked_items" :key="u.player_id" class="unranked-card">
            <img :src="u.provisional_tier_icon" :alt="u.provisional_tier_label" class="ur-icon" />
            <div class="ur-body">
              <div class="ur-top">
                <b>{{ u.game_id }}</b>
                <span class="mono ur-score">{{ u.score }}</span>
              </div>
              <div class="ur-meta mono">
                {{ u.games }}/{{ u.min_games }} 局 · {{ u.wins }}胜{{ u.losses }}负 · 参考{{ u.provisional_tier_label }}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 群播报弹窗 -->
    <el-dialog v-model="broadcastOpen" title="荣誉榜群播报" width="min(520px, 94vw)">
      <el-input v-model="broadcastText" type="textarea" :rows="12" readonly class="mono" />
      <template #footer>
        <el-button @click="broadcastOpen = false">关闭</el-button>
        <el-button type="primary" @click="copyBroadcastText">一键复制</el-button>
      </template>
    </el-dialog>

    <!-- 榜单设置弹窗（仅管理员） -->
    <el-dialog v-model="configOpen" title="荣誉榜设置" width="min(560px, 95vw)" destroy-on-close>
      <el-form label-width="112px" class="cfg-form">
        <el-form-item label="开启荣誉榜">
          <el-switch v-model="form.enabled" />
          <span class="form-hint">开启后店员可见，玩家端 `/p` 开放荣誉榜与个人徽章卡</span>
        </el-form-item>

        <el-form-item label="官网公开榜单">
          <el-switch v-model="form.public_enabled" :disabled="!form.enabled" />
          <span class="form-hint">开启后 `jg.mwdec25.cn/honors` 免登录展示完整 ID 榜单</span>
        </el-form-item>

        <el-form-item label="积分名称">
          <el-input
            v-model="form.score_name"
            maxlength="16"
            placeholder="留空默认「极光分」/「荣耀分」"
            clearable
            style="max-width: 240px"
          />
        </el-form-item>

        <el-form-item label="赛季起算日">
          <div class="inline-row">
            <el-date-picker
              v-model="form.season_start_date"
              type="date"
              value-format="YYYY-MM-DD"
              format="YYYY-MM-DD"
              placeholder="留空=累计全历史"
              clearable
              style="width: 180px"
            />
            <el-button size="small" @click="setSeasonToday">设为今天开新赛季</el-button>
          </div>
          <span class="form-hint">历史对局完整保留，随时可切回「全部历史」或调整起算日</span>
        </el-form-item>

        <el-divider content-position="left">计分与定级参数</el-divider>

        <div class="cfg-grid-2">
          <el-form-item label="起始分数">
            <el-input-number v-model="form.base_score" :min="-10000" :max="100000" :step="50" />
          </el-form-item>
          <el-form-item label="定级场次">
            <el-input-number v-model="form.min_games" :min="1" :max="100" />
          </el-form-item>
          <el-form-item label="胜场加分">
            <el-input-number v-model="form.win_delta" :min="1" :max="500" />
          </el-form-item>
          <el-form-item label="负场扣分">
            <el-input-number v-model="form.loss_delta" :min="0" :max="500" />
          </el-form-item>
        </div>

        <el-form-item label="最低保底分">
          <div class="inline-row">
            <el-switch v-model="form.floor_enabled" />
            <el-input-number
              v-if="form.floor_enabled"
              v-model="form.min_score"
              :min="-10000"
              :max="form.base_score"
              :step="50"
            />
          </div>
        </el-form-item>

        <el-divider content-position="left">五档马匹分数门槛（严格递减）</el-divider>

        <div class="tier-cfg-list">
          <div class="tier-cfg-row">
            <img src="/horse-icons/unicorn.png" alt="独角马" class="cfg-horse-img" />
            <span class="cfg-horse-name">独角马</span>
            <span class="muted small">≥</span>
            <el-input-number v-model="form.unicorn_min" :min="-10000" :max="100000" :step="25" size="small" />
          </div>
          <div class="tier-cfg-row">
            <img src="/horse-icons/top-horse.png" alt="上等马" class="cfg-horse-img" />
            <span class="cfg-horse-name">上等马</span>
            <span class="muted small">≥</span>
            <el-input-number v-model="form.top_min" :min="-10000" :max="100000" :step="25" size="small" />
          </div>
          <div class="tier-cfg-row">
            <img src="/horse-icons/middle-horse.png" alt="中等马" class="cfg-horse-img" />
            <span class="cfg-horse-name">中等马</span>
            <span class="muted small">≥</span>
            <el-input-number v-model="form.middle_min" :min="-10000" :max="100000" :step="25" size="small" />
          </div>
          <div class="tier-cfg-row">
            <img src="/horse-icons/low-horse.png" alt="下等马" class="cfg-horse-img" />
            <span class="cfg-horse-name">下等马</span>
            <span class="muted small">≥</span>
            <el-input-number v-model="form.low_min" :min="-10000" :max="100000" :step="25" size="small" />
          </div>
          <div class="tier-cfg-row muted-row">
            <img src="/horse-icons/niu-ma.png" alt="牛马" class="cfg-horse-img" />
            <span class="cfg-horse-name">牛马</span>
            <span class="muted small">&lt; {{ form.low_min }} 分</span>
          </div>
        </div>
      </el-form>

      <template #footer>
        <el-button @click="configOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveConfig">保存设置</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Setting } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { honorsApi } from '@/api'
import type { HonorBoardPayload, HonorPeriod, HonorSort } from '@/api/types'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const saving = ref(false)
const period = ref<HonorPeriod>('season')
const customRange = ref<[string, string] | null>(null)
const sortBy = ref<HonorSort>('score')
const selectedTier = ref('')
const keyword = ref('')
let searchTimer: number | null = null

const periodOptions: { value: HonorPeriod; label: string }[] = [
  { value: 'season', label: '当前赛季' },
  { value: 'all', label: '全部历史' },
  { value: 'month', label: '本月' },
  { value: 'week', label: '本周' },
  { value: '30d', label: '近30天' },
  { value: 'custom', label: '自定义' },
]

const sortOptions: { value: HonorSort; label: string }[] = [
  { value: 'score', label: '积分' },
  { value: 'net_wins', label: '净胜场' },
  { value: 'win_rate', label: '胜率' },
]

const board = ref<HonorBoardPayload>({
  merchant_name: '',
  config: {
    enabled: false,
    public_enabled: false,
    score_name: '极光分',
    score_name_custom: '',
    base_score: 1000,
    win_delta: 25,
    loss_delta: 20,
    floor_enabled: true,
    min_score: 0,
    min_games: 5,
    unicorn_min: 1250,
    top_min: 1100,
    middle_min: 950,
    low_min: 850,
    season_start_date: '',
  },
  total_sessions: 0,
  total_ranked: 0,
  total_unranked: 0,
  total_players: 0,
  tier_counts: {
    unicorn: 0,
    top: 0,
    middle: 0,
    low: 0,
    niuma: 0,
    unranked: 0,
  },
  tiers: [],
  items: [],
  unranked_items: [],
})

const config = computed(() => board.value.config)
const scoreName = computed(() => board.value.config.score_name || '荣耀分')
const leader = computed(() => (board.value.items.length ? board.value.items[0] : null))
const periodShortLabel = computed(() => board.value.period_label || '全部历史')

function rankClass(rank: number | null) {
  if (rank === 1) return 'r1'
  if (rank === 2) return 'r2'
  if (rank === 3) return 'r3'
  return ''
}

async function loadBoard() {
  loading.value = true
  try {
    const params: {
      period?: HonorPeriod
      date_from?: string
      date_to?: string
      sort?: HonorSort
      tier?: string
      q?: string
    } = {
      period: period.value,
      sort: sortBy.value,
    }
    if (period.value === 'custom' && customRange.value) {
      params.date_from = customRange.value[0]
      params.date_to = customRange.value[1]
    }
    if (selectedTier.value) params.tier = selectedTier.value
    if (keyword.value.trim()) params.q = keyword.value.trim()
    board.value = await honorsApi.overview(params)
  } catch {
    // 拦截器已统一提示错误
  } finally {
    loading.value = false
  }
}

function switchPeriod(next: HonorPeriod) {
  period.value = next
  if (next === 'custom' && !customRange.value) return
  void loadBoard()
}

function switchSort(next: HonorSort) {
  sortBy.value = next
  void loadBoard()
}

function selectTier(next: string) {
  selectedTier.value = next
  void loadBoard()
}

function onSearchInput() {
  if (searchTimer) window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(() => {
    void loadBoard()
  }, 220)
}

// 群播报
const broadcastOpen = ref(false)
const broadcastText = ref('')

function buildBroadcastText(): string {
  const ranked = board.value.items
  const lines: string[] = []
  lines.push(`🏆【${board.value.merchant_name || '频道'} · ${scoreName.value}荣誉榜】🏆`)
  lines.push(`📅 统计范围：${periodShortLabel.value}（共 ${board.value.total_sessions} 场）`)
  lines.push(
    `⚖️ 规则：初始 ${config.value.base_score} 分｜胜 +${config.value.win_delta} / 负 -${config.value.loss_delta}｜满 ${config.value.min_games} 局定级`,
  )
  lines.push('')

  const topList = ranked.slice(0, 5)
  if (topList.length) {
    lines.push('🔥 榜首风云（Top 5）：')
    topList.forEach((item, i) => {
      const medal = i === 0 ? '🥇' : i === 1 ? '🥈' : i === 2 ? '🥉' : `${i + 1}.`
      lines.push(
        `${medal} ${item.game_id}｜${item.tier_label}｜${item.score}分（${item.wins}胜${item.losses}负 · ${item.win_rate.toFixed(1)}%）`,
      )
    })
  }

  const niumaList = ranked.filter((item) => item.tier === 'niuma').slice(-3).reverse()
  if (niumaList.length) {
    lines.push('')
    lines.push('🐮 牛马加油站：')
    niumaList.forEach((item) => {
      lines.push(`· ${item.game_id}｜${item.score}分（${item.wins}胜${item.losses}负）`)
    })
  }

  lines.push('')
  if (config.value.enabled && config.value.public_enabled) {
    lines.push('🔎 完整榜单：https://jg.mwdec25.cn/honors')
  } else if (config.value.enabled) {
    lines.push('🔎 完整榜单请登录玩家端查看：https://jg.mwdec25.cn/p')
  }
  return lines.join('\n')
}

function openBroadcast() {
  broadcastText.value = buildBroadcastText()
  broadcastOpen.value = true
}

async function copyBroadcastText() {
  try {
    await navigator.clipboard.writeText(broadcastText.value)
    ElMessage.success('已复制群播报文案')
  } catch {
    ElMessage.warning('复制失败，请手动全选文本框复制')
  }
}

// 配置弹窗
const configOpen = ref(false)
const form = reactive({
  enabled: false,
  public_enabled: false,
  score_name: '',
  season_start_date: '' as string | null,
  base_score: 1000,
  win_delta: 25,
  loss_delta: 20,
  floor_enabled: true,
  min_score: 0,
  min_games: 5,
  unicorn_min: 1250,
  top_min: 1100,
  middle_min: 950,
  low_min: 850,
})

function openConfig() {
  const c = board.value.config
  form.enabled = Boolean(c.enabled)
  form.public_enabled = Boolean(c.public_enabled)
  form.score_name = c.score_name_custom ?? ''
  form.season_start_date = c.season_start_date || null
  form.base_score = c.base_score
  form.win_delta = c.win_delta
  form.loss_delta = c.loss_delta
  form.floor_enabled = Boolean(c.floor_enabled)
  form.min_score = c.min_score
  form.min_games = c.min_games
  form.unicorn_min = c.unicorn_min ?? 1250
  form.top_min = c.top_min ?? 1100
  form.middle_min = c.middle_min ?? 950
  form.low_min = c.low_min ?? 850
  configOpen.value = true
}

function setSeasonToday() {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  form.season_start_date = `${y}-${m}-${day}`
}

async function saveConfig() {
  if (!(form.unicorn_min > form.top_min && form.top_min > form.middle_min && form.middle_min > form.low_min)) {
    ElMessage.warning('五档阈值必须严格递减：独角马 > 上等马 > 中等马 > 下等马')
    return
  }
  if (form.floor_enabled && form.min_score > form.base_score) {
    ElMessage.warning('保底分数不能高于起始分数')
    return
  }
  saving.value = true
  try {
    await honorsApi.updateConfig({
      enabled: form.enabled,
      public_enabled: form.enabled ? form.public_enabled : false,
      score_name: form.score_name.trim(),
      season_start_date: form.season_start_date || '',
      base_score: form.base_score,
      win_delta: form.win_delta,
      loss_delta: form.loss_delta,
      floor_enabled: form.floor_enabled,
      min_score: form.min_score,
      min_games: form.min_games,
      unicorn_min: form.unicorn_min,
      top_min: form.top_min,
      middle_min: form.middle_min,
      low_min: form.low_min,
    })
    ElMessage.success('荣誉榜设置已保存')
    configOpen.value = false
    await loadBoard()
  } catch {
    // 拦截器已统一提示错误
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void loadBoard()
})
</script>

<style scoped>
.honors-view {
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
  padding: 14px 16px;
  border-radius: 12px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.tag-group {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.kpi-label {
  font-size: 12px;
  color: var(--app-text-muted);
}

.kpi-val {
  font-size: 20px;
  line-height: 1.2;
}

.kpi-sub {
  font-size: 12px;
  color: var(--app-text-muted);
}

.leader-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.leader-badge {
  width: 44px;
  height: 44px;
  object-fit: contain;
  flex: none;
}

.leader-meta {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.leader-name {
  font-size: 15px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tier-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
  gap: 8px;
}

.tier-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  cursor: pointer;
  color: inherit;
  font: inherit;
  text-align: left;
  transition: border-color 0.15s ease, transform 0.15s ease;
}

.tier-chip:hover {
  border-color: var(--el-color-primary);
  transform: translateY(-1px);
}

.tier-chip.active {
  border-color: var(--el-color-primary);
  box-shadow: 0 0 0 1px var(--el-color-primary) inset;
}

.tc-icon {
  width: 34px;
  height: 34px;
  object-fit: contain;
  flex: none;
}

.tc-info {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.tc-info b {
  font-size: 13px;
}

.tc-info span {
  font-size: 11px;
  color: var(--app-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.main-panel {
  padding: 14px;
  border-radius: 12px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.rank-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 26px;
  border-radius: 999px;
  font-weight: 700;
  font-size: 13px;
  background: var(--app-bg-subtle);
}

.rank-badge.r1 {
  background: linear-gradient(135deg, #fde047, #f59e0b);
  color: #451a03;
}

.rank-badge.r2 {
  background: linear-gradient(135deg, #e2e8f0, #94a3b8);
  color: #0f172a;
}

.rank-badge.r3 {
  background: linear-gradient(135deg, #fed7aa, #c2410c);
  color: #fff;
}

.badge-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.row-horse-img {
  width: 38px;
  height: 38px;
  object-fit: contain;
  flex: none;
}

.tier-text {
  font-weight: 600;
  font-size: 13px;
}

.score-num {
  font-size: 16px;
}

.win-num {
  color: var(--el-color-success);
  font-weight: 600;
}

.loss-num {
  color: var(--el-color-danger);
  font-weight: 600;
}

.unranked-section {
  border-top: 1px dashed var(--app-border);
  padding-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.sub-head {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-muted);
}

.unranked-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 8px;
}

.unranked-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--app-bg-subtle);
}

.ur-icon {
  width: 32px;
  height: 32px;
  object-fit: contain;
  opacity: 0.8;
}

.ur-body {
  flex: 1;
  min-width: 0;
}

.ur-top {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  font-size: 13px;
}

.ur-top b {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ur-meta {
  font-size: 11px;
  color: var(--app-text-muted);
}

.cfg-form .form-hint {
  margin-left: 10px;
  font-size: 12px;
  color: var(--app-text-muted);
}

.inline-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cfg-grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px 10px;
}

.tier-cfg-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.tier-cfg-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
}

.cfg-horse-img {
  width: 32px;
  height: 32px;
  object-fit: contain;
}

.cfg-horse-name {
  width: 56px;
  font-weight: 600;
  font-size: 13px;
}

@media (max-width: 960px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .kpi-grid,
  .cfg-grid-2 {
    grid-template-columns: 1fr;
  }
}
</style>
