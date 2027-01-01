<template>
  <div class="page lottery-view">
    <div class="page-head">
      <el-button link @click="router.push({ name: 'tools' })">← 返回小工具</el-button>
      <span class="page-title">幸运抽奖</span>
      <span class="page-sub">
        玩家端九宫格抽奖：打几局抽几局（当日有效不跨天，仅计实扣茶水未撤回对局）；现金自动入账并记频道支出，实物待核销，不含赠金
      </span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="loadAll">刷新</el-button>
      <el-button
        v-if="auth.isAdmin"
        type="warning"
        size="small"
        :icon="Plus"
        @click="openGrantDialog"
      >
        增加次数
      </el-button>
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
        <b class="kpi-val">
          打 1 局抽 1 次
        </b>
        <small class="kpi-sub">
          {{ config.max_draws_per_day ? `每日上限 ${config.max_draws_per_day} 次` : '不限每日上限' }} · {{ String(config.reset_hour).padStart(2, '0') }}:00 重置不累计 · 经办：{{
            config.reward_operator?.display_name || '未设置'
          }}
        </small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">今日抽奖（{{ todayDay }}）</span>
        <b class="kpi-val mono">{{ stats.today_draws }} 次</b>
        <small class="kpi-sub">
          参与 {{ stats.today_players ?? 0 }} 人 · 中奖 {{ stats.today_wins }} 次
          <template v-if="(stats.bonus_draws_remaining_total ?? 0) > 0">
            · 待抽赠送 {{ stats.bonus_draws_remaining_total }} 次
          </template>
        </small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">待核销实物</span>
        <b class="kpi-val mono" :class="{ warn: stats.pending_count > 0 }">
          {{ stats.pending_count }} 件
        </b>
        <small class="kpi-sub">实物奖品需管理员核销领取</small>
      </div>

      <div class="kpi-card">
        <span class="kpi-label">累计奖品支出</span>
        <b class="kpi-val mono diff-out">¥{{ formatCents(stats.total_cost_cents) }}</b>
        <small class="kpi-sub">
          现金押金 ¥{{ formatCents(stats.total_deposit_cents) }} · 实物核销 ¥{{
            formatCents(Math.max(0, stats.total_cost_cents - stats.total_deposit_cents))
          }}
        </small>
      </div>
    </section>

    <el-tabs v-model="activeTab" class="lottery-tabs">
      <!-- Tab 1: 九宫格奖池配置 -->
      <el-tab-pane label="奖池配置（8 格）" name="prizes">
        <section class="panel">
          <div class="section-head">
            <div>
              <span class="section-title">固定 8 格奖品与概率权重</span>
              <span class="muted small ml8">
                总权重：{{ draftTotalWeight }} · 启用 {{ draftEnabledCount }} 格（按权重自动换算百分比）
              </span>
            </div>
            <div class="head-actions">
              <el-button v-if="auth.isAdmin" size="small" @click="resetDraft">重置未保存改动</el-button>
              <el-button
                v-if="auth.isAdmin"
                type="primary"
                size="small"
                :loading="savingPrizes"
                @click="savePrizes"
              >
                保存奖池
              </el-button>
            </div>
          </div>

          <el-alert
            v-if="!hasAnyActiveSlot"
            type="info"
            :closable="false"
            show-icon
            class="mb12"
            title="当前奖池为空：请至少配置 1 个启用且权重 > 0 的奖品保存后，再前往「活动设置」开启活动。若有有限库存奖品，建议保留 1 格无限量的「谢谢参与」作为售罄兜底。"
          />
          <el-alert
            v-else-if="hasLimitedWithoutFallback"
            type="warning"
            :closable="false"
            show-icon
            class="mb12"
            title="提示：当前配置了有限库存奖品，但未启用「谢谢参与」兜底格；当某奖品抽完后，其权重会被忽略并按其余有货奖品重新分配。"
          />

          <div class="prize-edit-grid">
            <div
              v-for="(slot, idx) in prizeDraft"
              :key="slot.slot_index"
              class="slot-card"
              :class="{ 'is-enabled': slot.enabled }"
            >
              <div class="sc-head">
                <span class="sc-index">第 {{ idx + 1 }} 格</span>
                <span v-if="slot.enabled && slot.weight > 0 && draftTotalWeight > 0" class="sc-prob mono">
                  {{ calcDraftProb(slot) }}%
                </span>
                <span v-else class="muted small">未启用</span>
                <div class="spacer"></div>
                <el-button
                  v-if="auth.isAdmin"
                  link
                  size="small"
                  type="danger"
                  @click="clearSlot(idx)"
                >
                  清空
                </el-button>
                <el-switch
                  v-model="slot.enabled"
                  :disabled="!auth.isAdmin"
                  size="small"
                  aria-label="启用该格子"
                />
              </div>

              <div class="sc-fields">
                <div class="sc-row">
                  <label>类型</label>
                  <el-select
                    v-model="slot.prize_type"
                    :disabled="!auth.isAdmin"
                    size="small"
                    style="flex: 1"
                    @change="onSlotTypeChange(slot)"
                  >
                    <el-option label="谢谢参与" value="empty" />
                    <el-option label="现金押金（自动入账记支出）" value="deposit" />
                    <el-option label="实物 / 自定义（待核销）" value="custom" />
                  </el-select>
                </div>

                <div class="sc-row">
                  <label>名称</label>
                  <el-input
                    v-model="slot.name"
                    :disabled="!auth.isAdmin"
                    size="small"
                    maxlength="24"
                    :placeholder="slot.prize_type === 'empty' ? '如：谢谢参与' : '如：押金 ¥18 / 奶茶一杯'"
                  />
                </div>

                <div v-if="slot.prize_type === 'deposit'" class="sc-row">
                  <label>金额(元)</label>
                  <el-input
                    v-model="slot.amountText"
                    :disabled="!auth.isAdmin"
                    size="small"
                    placeholder="例如 18 或 8.8"
                  />
                </div>

                <div class="sc-row">
                  <label>权重</label>
                  <el-input-number
                    v-model="slot.weight"
                    :disabled="!auth.isAdmin"
                    :min="0"
                    :max="1000000"
                    :step="1"
                    size="small"
                    controls-position="right"
                    style="width: 100%"
                  />
                </div>

                <template v-if="slot.prize_type !== 'empty'">
                  <div class="sc-row">
                    <label>总库存</label>
                    <el-input
                      v-model="slot.stockTotalText"
                      :disabled="!auth.isAdmin"
                      size="small"
                      placeholder="留空=无限量"
                    />
                  </div>
                  <div class="sc-row">
                    <label>日限量</label>
                    <el-input
                      v-model="slot.dailyLimitText"
                      :disabled="!auth.isAdmin"
                      size="small"
                      placeholder="留空=无限量"
                    />
                  </div>
                  <div class="sc-meta muted small">
                    <span>累计已抽 {{ slot.stock_used }}</span>
                    <span>今日已抽 {{ slot.daily_used }}</span>
                    <el-checkbox
                      v-if="auth.isAdmin && slot.stock_used > 0"
                      v-model="slot.reset_stock_used"
                      size="small"
                    >
                      保存时归零已抽
                    </el-checkbox>
                  </div>
                </template>
                <div v-else class="sc-meta muted small">
                  谢谢参与不限制库存，作为其他奖品售罄后的兜底格
                </div>
              </div>
            </div>
          </div>
        </section>
      </el-tab-pane>

      <!-- Tab 2: 中奖记录与核销 -->
      <el-tab-pane :label="drawsTabLabel" name="draws">
        <section class="panel">
          <div class="filter-bar">
            <el-date-picker
              v-model="filterDay"
              type="date"
              value-format="YYYY-MM-DD"
              format="YYYY-MM-DD"
              placeholder="全部日期"
              clearable
              size="small"
              style="width: 140px"
              @change="onFilterChange"
            />
            <el-select
              v-model="filterStatus"
              size="small"
              style="width: 120px"
              @change="onFilterChange"
            >
              <el-option label="全部状态" value="all" />
              <el-option label="待核销" value="pending" />
              <el-option label="已核销" value="redeemed" />
              <el-option label="已入账/完成" value="fulfilled" />
            </el-select>
            <el-select
              v-model="filterType"
              size="small"
              style="width: 120px"
              @change="onFilterChange"
            >
              <el-option label="全部类型" value="all" />
              <el-option label="现金押金" value="deposit" />
              <el-option label="实物/自定义" value="custom" />
              <el-option label="谢谢参与" value="empty" />
            </el-select>
            <el-input
              v-model="filterQuery"
              size="small"
              placeholder="搜玩家 ID / 奖品名"
              clearable
              style="width: 180px"
              @keyup.enter="onFilterChange"
              @clear="onFilterChange"
            />
            <el-button size="small" @click="onFilterChange">查询</el-button>
            <div class="spacer"></div>
            <el-button
              size="small"
              type="primary"
              plain
              :disabled="!winningDrawsInPage.length"
              @click="copyBroadcast"
            >
              复制群播报
            </el-button>
          </div>

          <el-table v-loading="drawsLoading" :data="draws" stripe size="small">
            <el-table-column prop="lottery_day" label="抽奖日" width="105" />
            <el-table-column prop="game_id" label="玩家" min-width="120" />
            <el-table-column label="奖品" min-width="150">
              <template #default="{ row }">
                <span>{{ row.prize_name }}</span>
                <span v-if="row.prize_type === 'deposit'" class="mono amt-in ml6">
                  ¥{{ formatYuanShort(row.amount_cents) }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="次序 / 局数" width="144" align="center">
              <template #default="{ row }">
                <span class="mono">第{{ row.draw_seq ?? 1 }}次 · {{ row.games_count }}局</span>
                <el-tag
                  v-if="row.source === 'grant'"
                  size="small"
                  type="primary"
                  effect="plain"
                  class="ml6"
                >
                  赠送
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="96" align="center">
              <template #default="{ row }">
                <el-tag
                  size="small"
                  :type="drawStatusType(row)"
                  :effect="row.status === 'pending' ? 'dark' : 'light'"
                >
                  {{ drawStatusLabel(row) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="成本(频道支出)" width="118" align="right">
              <template #default="{ row }">
                <span v-if="(row.cost_cents ?? 0) > 0" class="mono diff-out">
                  ¥{{ formatCents(row.cost_cents) }}
                </span>
                <span v-else class="muted">—</span>
              </template>
            </el-table-column>
            <el-table-column label="核销 / 备注" min-width="160">
              <template #default="{ row }">
                <div v-if="row.redeemed_at" class="small">
                  {{ row.redeemed_by?.display_name || '' }} {{ formatShort(row.redeemed_at) }}
                  <div v-if="row.redeem_note" class="muted">{{ row.redeem_note }}</div>
                </div>
                <span v-else class="muted small">{{ formatShort(row.created_at) }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="auth.isAdmin" label="操作" width="90" fixed="right" align="center">
              <template #default="{ row }">
                <el-button
                  v-if="row.prize_type === 'custom' && row.status === 'pending'"
                  type="primary"
                  size="small"
                  link
                  @click="openRedeem(row)"
                >
                  核销
                </el-button>
                <span v-else class="muted small">—</span>
              </template>
            </el-table-column>
          </el-table>

          <div v-if="drawsTotal > drawsPageSize" class="pager-wrap">
            <el-pagination
              v-model:current-page="drawsPage"
              :page-size="drawsPageSize"
              :total="drawsTotal"
              layout="total, prev, pager, next"
              small
              @current-change="loadDraws"
            />
          </div>
        </section>
      </el-tab-pane>

      <!-- Tab 3: 手动加次记录（仅留痕，无撤回） -->
      <el-tab-pane label="加次记录" name="grants">
        <section class="panel">
          <div class="filter-bar">
            <el-input
              v-model="grantQuery"
              size="small"
              placeholder="搜玩家 ID / 备注"
              clearable
              style="width: 200px"
              @keyup.enter="onGrantFilterChange"
              @clear="onGrantFilterChange"
            />
            <el-button size="small" @click="onGrantFilterChange">查询</el-button>
            <div class="spacer"></div>
            <el-button
              v-if="auth.isAdmin"
              type="warning"
              size="small"
              :icon="Plus"
              @click="openGrantDialog"
            >
              增加次数
            </el-button>
          </div>

          <el-table v-loading="grantsLoading" :data="grants" stripe size="small" empty-text="暂无手动加次记录">
            <el-table-column label="时间" width="140">
              <template #default="{ row }">
                <span class="muted small">{{ formatShort(row.created_at) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="game_id" label="玩家" min-width="130" />
            <el-table-column label="赠送次数" width="96" align="center">
              <template #default="{ row }">
                <b class="mono amt-in">+{{ row.count }}</b>
              </template>
            </el-table-column>
            <el-table-column label="已用 / 剩余" width="112" align="center">
              <template #default="{ row }">
                <span class="mono">{{ row.used_count }} / <b>{{ row.remaining_count }}</b></span>
              </template>
            </el-table-column>
            <el-table-column label="操作人" width="120">
              <template #default="{ row }">
                <span>{{ row.operator?.display_name || '-' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="备注" min-width="180">
              <template #default="{ row }">
                <span class="muted small">{{ row.note || '—' }}</span>
              </template>
            </el-table-column>
          </el-table>

          <div v-if="grantsTotal > grantsPageSize" class="pager-wrap">
            <el-pagination
              v-model:current-page="grantsPage"
              :page-size="grantsPageSize"
              :total="grantsTotal"
              layout="total, prev, pager, next"
              small
              @current-change="loadGrants"
            />
          </div>
        </section>
      </el-tab-pane>
    </el-tabs>

    <!-- 手动增加抽奖次数弹窗 -->
    <el-dialog v-model="grantVisible" title="手动增加抽奖次数" width="min(440px, 94vw)">
      <div class="muted small mb12">
        赠送的抽奖次数<b>长期有效</b>直到抽完，不受每日次数上限限制；玩家抽奖时优先消耗今日对局次数。仅记录留痕，不可撤回。
      </div>
      <el-form label-width="90px" size="small">
        <el-form-item label="选择玩家">
          <el-select
            v-model="grantForm.player_id"
            filterable
            remote
            reserve-keyword
            placeholder="输入游戏 ID 搜索"
            :remote-method="searchGrantPlayers"
            :loading="grantPlayersLoading"
            style="width: 100%"
          >
            <el-option
              v-for="p in grantPlayerOptions"
              :key="p.id"
              :label="p.game_id"
              :value="p.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="增加次数">
          <el-input-number v-model="grantForm.count" :min="1" :max="100" :step="1" />
          <span class="muted small ml8">次（1 ~ 100）</span>
        </el-form-item>
        <el-form-item label="备注">
          <el-input
            v-model="grantForm.note"
            type="textarea"
            :rows="2"
            maxlength="200"
            show-word-limit
            placeholder="选填，如：活动补偿 / 连胜奖励"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="grantVisible = false">取消</el-button>
        <el-button type="primary" :loading="grantSubmitting" @click="submitGrant">
          确认赠送
        </el-button>
      </template>
    </el-dialog>

    <!-- 活动设置弹窗 -->
    <el-dialog v-model="configVisible" title="幸运抽奖活动设置" width="min(460px, 94vw)">
      <el-form label-width="120px" size="small">
        <el-form-item label="开启抽奖活动">
          <el-switch v-model="configForm.enabled" />
          <span class="muted small ml8">关闭后玩家端自动隐藏「抽奖」入口</span>
        </el-form-item>
        <el-form-item label="每日次数上限">
          <el-input
            v-model="configForm.maxDrawsText"
            clearable
            style="width: 140px"
            placeholder="留空=不限"
          />
          <span class="muted small ml8">次（打几局抽几局，当日有效不跨天累计）</span>
        </el-form-item>
        <el-form-item label="重置时间点">
          <el-select v-model="configForm.reset_hour" style="width: 140px">
            <el-option
              v-for="h in 24"
              :key="h - 1"
              :label="`${String(h - 1).padStart(2, '0')}:00`"
              :value="h - 1"
            />
          </el-select>
          <span class="muted small ml8">东八区整点重置，默认 00:00</span>
        </el-form-item>
        <el-form-item label="发奖经办账号">
          <el-select v-model="configForm.reward_operator_id" placeholder="自动取发工资号" style="width: 220px">
            <el-option
              v-for="op in operators"
              :key="op.id"
              :label="op.display_name || op.username"
              :value="op.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="展示概率与库存">
          <el-switch v-model="configForm.show_probability" />
          <span class="muted small ml8">关闭后玩家端隐藏具体百分比与剩余件数</span>
        </el-form-item>
        <el-form-item label="展示中奖播报">
          <el-switch v-model="configForm.show_winners" />
          <span class="muted small ml8">仅登录玩家端可见，不含余额等敏感信息</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="configVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingConfig" @click="saveConfig">保存设置</el-button>
      </template>
    </el-dialog>

    <!-- 实物核销弹窗 -->
    <el-dialog v-model="redeemVisible" title="核销实物 / 自定义奖品" width="min(420px, 94vw)">
      <div v-if="redeemTarget" class="redeem-summary mb12">
        <div>玩家：<b>{{ redeemTarget.game_id }}</b>（{{ redeemTarget.lottery_day }}）</div>
        <div>奖品：<b>{{ redeemTarget.prize_name }}</b></div>
      </div>
      <el-form label-width="100px" size="small">
        <el-form-item label="成本金额(元)">
          <el-input
            v-model="redeemCostText"
            placeholder="留空或 0 表示不记频道支出"
          />
          <div class="muted small mt4">填写 > 0 时将自动记一笔「频道支出」</div>
        </el-form-item>
        <el-form-item label="核销备注">
          <el-input
            v-model="redeemNote"
            type="textarea"
            :rows="2"
            maxlength="200"
            show-word-limit
            placeholder="选填，如：已发奶茶 / 免茶水券已登记"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="redeemVisible = false">取消</el-button>
        <el-button type="primary" :loading="redeeming" @click="submitRedeem">确认核销</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Plus, Setting } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { lotteryApi, playerApi } from '@/api'
import type {
  LotteryConfig,
  LotteryDrawRow,
  LotteryGrantRow,
  LotteryPrizeSlot,
  LotteryPrizeType,
  PlayerOption,
  UserBrief,
} from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { formatShort } from '@/utils/datetime'
import { formatCents, formatYuanShort, parseYuan } from '@/utils/money'

interface DraftSlot {
  slot_index: number
  name: string
  prize_type: LotteryPrizeType
  amountText: string
  weight: number
  enabled: boolean
  stockTotalText: string
  dailyLimitText: string
  stock_used: number
  daily_used: number
  reset_stock_used: boolean
}

const router = useRouter()
const auth = useAuthStore()

const loading = ref(false)
const activeTab = ref<'prizes' | 'draws' | 'grants'>('prizes')
const todayDay = ref('')
const operators = ref<UserBrief[]>([])
const config = ref<LotteryConfig>({
  enabled: false,
  min_games: 7,
  max_draws_per_day: null,
  reset_hour: 0,
  reward_operator_id: null,
  reward_operator: null,
  show_probability: true,
  show_winners: true,
})
const stats = ref({
  today_draws: 0,
  today_wins: 0,
  today_players: 0,
  total_draws: 0,
  pending_count: 0,
  total_deposit_cents: 0,
  total_cost_cents: 0,
  bonus_draws_remaining_total: 0,
})
const savedPrizes = ref<LotteryPrizeSlot[]>([])
const prizeDraft = ref<DraftSlot[]>([])
const savingPrizes = ref(false)

// 活动设置弹窗
const configVisible = ref(false)
const savingConfig = ref(false)
const configForm = reactive({
  enabled: false,
  maxDrawsText: '',
  reset_hour: 0,
  reward_operator_id: null as number | null,
  show_probability: true,
  show_winners: true,
})

// 中奖记录与核销
const drawsLoading = ref(false)
const draws = ref<LotteryDrawRow[]>([])
const drawsTotal = ref(0)
const drawsPage = ref(1)
const drawsPageSize = 30
const filterDay = ref<string | null>(null)
const filterStatus = ref('all')
const filterType = ref('all')
const filterQuery = ref('')

const redeemVisible = ref(false)
const redeeming = ref(false)
const redeemTarget = ref<LotteryDrawRow | null>(null)
const redeemCostText = ref('')
const redeemNote = ref('')

function toDraft(slot: LotteryPrizeSlot): DraftSlot {
  return {
    slot_index: slot.slot_index,
    name: slot.name,
    prize_type: slot.prize_type,
    amountText: slot.amount_cents > 0 ? formatYuanShort(slot.amount_cents) : '',
    weight: slot.weight,
    enabled: slot.enabled,
    stockTotalText: slot.stock_total !== null ? String(slot.stock_total) : '',
    dailyLimitText: slot.daily_limit !== null ? String(slot.daily_limit) : '',
    stock_used: slot.stock_used,
    daily_used: slot.daily_used,
    reset_stock_used: false,
  }
}

function resetDraft() {
  prizeDraft.value = savedPrizes.value.map(toDraft)
}

const draftTotalWeight = computed(() =>
  prizeDraft.value.reduce((sum, s) => sum + (s.enabled && s.weight > 0 ? s.weight : 0), 0),
)

const draftEnabledCount = computed(
  () => prizeDraft.value.filter((s) => s.enabled).length,
)

const hasAnyActiveSlot = computed(() =>
  prizeDraft.value.some((s) => s.enabled && s.weight > 0 && s.name.trim() !== ''),
)

const hasLimitedWithoutFallback = computed(() => {
  const hasLimited = prizeDraft.value.some(
    (s) =>
      s.enabled &&
      s.prize_type !== 'empty' &&
      (s.stockTotalText.trim() !== '' || s.dailyLimitText.trim() !== ''),
  )
  const hasFallback = prizeDraft.value.some(
    (s) => s.enabled && s.prize_type === 'empty' && s.weight > 0,
  )
  return hasLimited && !hasFallback
})

const drawsTabLabel = computed(() =>
  stats.value.pending_count > 0
    ? `中奖记录与核销（待核销 ${stats.value.pending_count}）`
    : '中奖记录与核销',
)

const winningDrawsInPage = computed(() =>
  draws.value.filter((d) => d.prize_type !== 'empty'),
)

function calcDraftProb(slot: DraftSlot): string {
  if (!slot.enabled || slot.weight <= 0 || draftTotalWeight.value <= 0) return '0'
  return Number(((slot.weight * 100) / draftTotalWeight.value).toFixed(2)).toString()
}

function onSlotTypeChange(slot: DraftSlot) {
  if (slot.prize_type !== 'deposit') slot.amountText = ''
  if (slot.prize_type === 'empty') {
    slot.stockTotalText = ''
    slot.dailyLimitText = ''
    if (!slot.name.trim()) slot.name = '谢谢参与'
  }
}

function clearSlot(idx: number) {
  const s = prizeDraft.value[idx]
  s.enabled = false
  s.prize_type = 'empty'
  s.name = ''
  s.amountText = ''
  s.weight = 0
  s.stockTotalText = ''
  s.dailyLimitText = ''
  s.reset_stock_used = false
}

function parseOptionalNonNegInt(text: string, label: string): number | null {
  const trimmed = text.trim()
  if (!trimmed) return null
  if (!/^\d+$/.test(trimmed)) {
    throw new Error(`${label}必须是非负整数或留空`)
  }
  return Number(trimmed)
}

async function savePrizes() {
  const payload: {
    slot_index: number
    name: string
    prize_type: LotteryPrizeType
    amount_cents: number
    weight: number
    enabled: boolean
    stock_total: number | null
    daily_limit: number | null
    reset_stock_used: boolean
  }[] = []

  try {
    for (let i = 0; i < prizeDraft.value.length; i++) {
      const s = prizeDraft.value[i]
      let amountCents = 0
      if (s.prize_type === 'deposit') {
        const trimmedAmt = s.amountText.trim()
        if (trimmedAmt) {
          const parsed = parseYuan(trimmedAmt)
          if (parsed === null || parsed <= 0) {
            throw new Error(`第 ${i + 1} 格押金金额格式不正确`)
          }
          amountCents = parsed
        } else if (s.enabled) {
          throw new Error(`第 ${i + 1} 格已启用为现金押金，请填写金额`)
        }
      }
      const stockTotal =
        s.prize_type === 'empty'
          ? null
          : parseOptionalNonNegInt(s.stockTotalText, `第 ${i + 1} 格总库存`)
      const dailyLimit =
        s.prize_type === 'empty'
          ? null
          : parseOptionalNonNegInt(s.dailyLimitText, `第 ${i + 1} 格每日限量`)
      payload.push({
        slot_index: s.slot_index,
        name: s.name.trim(),
        prize_type: s.prize_type,
        amount_cents: amountCents,
        weight: Math.max(0, Math.trunc(Number(s.weight || 0))),
        enabled: s.enabled,
        stock_total: stockTotal,
        daily_limit: dailyLimit,
        reset_stock_used: s.reset_stock_used,
      })
    }
  } catch (err) {
    ElMessage.warning(err instanceof Error ? err.message : '奖池参数有误')
    return
  }

  savingPrizes.value = true
  try {
    const res = await lotteryApi.savePrizes(payload)
    savedPrizes.value = res.prizes
    resetDraft()
    ElMessage.success('奖池已保存')
  } finally {
    savingPrizes.value = false
  }
}

function openConfig() {
  configForm.enabled = config.value.enabled
  configForm.maxDrawsText =
    config.value.max_draws_per_day !== null && config.value.max_draws_per_day !== undefined
      ? String(config.value.max_draws_per_day)
      : ''
  configForm.reset_hour = config.value.reset_hour
  configForm.reward_operator_id = config.value.reward_operator_id
  configForm.show_probability = config.value.show_probability
  configForm.show_winners = config.value.show_winners
  configVisible.value = true
}

async function saveConfig() {
  let maxDrawsPerDay: number | null = null
  const rawMax = configForm.maxDrawsText.trim()
  if (rawMax) {
    if (!/^\d+$/.test(rawMax) || Number(rawMax) < 1 || Number(rawMax) > 200) {
      ElMessage.warning('每日次数上限需为 1 ~ 200 的整数，或留空表示不限')
      return
    }
    maxDrawsPerDay = Number(rawMax)
  }

  savingConfig.value = true
  try {
    config.value = await lotteryApi.updateConfig({
      enabled: configForm.enabled,
      max_draws_per_day: maxDrawsPerDay,
      reset_hour: configForm.reset_hour,
      reward_operator_id: configForm.reward_operator_id,
      show_probability: configForm.show_probability,
      show_winners: configForm.show_winners,
    })
    configVisible.value = false
    ElMessage.success('抽奖设置已保存')
    await loadOverview()
  } finally {
    savingConfig.value = false
  }
}

function drawStatusLabel(row: LotteryDrawRow): string {
  if (row.prize_type === 'empty') return '谢谢参与'
  if (row.prize_type === 'deposit') return '已入账'
  return row.status === 'redeemed' ? '已核销' : '待核销'
}

function drawStatusType(row: LotteryDrawRow): 'success' | 'warning' | 'info' {
  if (row.prize_type === 'empty') return 'info'
  if (row.prize_type === 'deposit') return 'success'
  return row.status === 'redeemed' ? 'success' : 'warning'
}

function openRedeem(row: LotteryDrawRow) {
  redeemTarget.value = row
  redeemCostText.value = ''
  redeemNote.value = ''
  redeemVisible.value = true
}

async function submitRedeem() {
  if (!redeemTarget.value) return
  let costCents = 0
  const rawCost = redeemCostText.value.trim()
  if (rawCost && rawCost !== '0' && rawCost !== '0.0' && rawCost !== '0.00') {
    const parsed = parseYuan(rawCost)
    if (parsed === null || parsed < 0) {
      ElMessage.warning('成本金额格式不正确，请填写非负数字（最多两位小数）')
      return
    }
    costCents = parsed
  }

  redeeming.value = true
  try {
    await lotteryApi.redeem(redeemTarget.value.id, {
      cost_cents: costCents,
      note: redeemNote.value.trim(),
    })
    redeemVisible.value = false
    ElMessage.success(costCents > 0 ? '已核销并同步记频道支出' : '已核销')
    await loadAll()
  } finally {
    redeeming.value = false
  }
}

async function copyBroadcast() {
  const rows = winningDrawsInPage.value
  if (!rows.length) return
  const header = filterDay.value ? `🎉 ${filterDay.value} 幸运抽奖中奖名单` : '🎉 幸运抽奖中奖播报'
  const lines = rows.map((r, i) => {
    const tail = r.prize_type === 'deposit' ? '（押金已到账）' : r.status === 'redeemed' ? '（已核销）' : '（联系管理领奖）'
    return `${i + 1}. ${r.game_id} 抽中「${r.prize_name}」${tail}`
  })
  const text = `${header}\n${lines.join('\n')}`
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制群播报文本')
  } catch {
    ElMessage.warning('复制失败，请检查浏览器剪贴板权限')
  }
}

// 手动增加抽奖次数与加次记录
const grantsLoading = ref(false)
const grants = ref<LotteryGrantRow[]>([])
const grantsTotal = ref(0)
const grantsPage = ref(1)
const grantsPageSize = 30
const grantQuery = ref('')

const grantVisible = ref(false)
const grantSubmitting = ref(false)
const grantPlayersLoading = ref(false)
const grantPlayerOptions = ref<PlayerOption[]>([])
const grantForm = reactive({
  player_id: null as number | null,
  count: 1,
  note: '',
})

async function searchGrantPlayers(keyword: string) {
  grantPlayersLoading.value = true
  try {
    grantPlayerOptions.value = await playerApi.options({ keyword: keyword.trim(), limit: 20 })
  } finally {
    grantPlayersLoading.value = false
  }
}

function openGrantDialog() {
  grantForm.player_id = null
  grantForm.count = 1
  grantForm.note = ''
  grantVisible.value = true
  void searchGrantPlayers('')
}

async function submitGrant() {
  if (!grantForm.player_id) {
    ElMessage.warning('请选择要增加次数的玩家')
    return
  }
  grantSubmitting.value = true
  try {
    const res = await lotteryApi.createGrant({
      player_id: grantForm.player_id,
      count: grantForm.count,
      note: grantForm.note.trim(),
    })
    grantVisible.value = false
    ElMessage.success(`已为「${res.game_id}」赠送 ${res.count} 次抽奖机会（长期有效）`)
    await Promise.all([loadOverview(), loadGrants()])
  } finally {
    grantSubmitting.value = false
  }
}

async function loadGrants() {
  grantsLoading.value = true
  try {
    const res = await lotteryApi.grants({
      q: grantQuery.value.trim() || undefined,
      page: grantsPage.value,
      page_size: grantsPageSize,
    })
    grants.value = res.items
    grantsTotal.value = res.total
  } finally {
    grantsLoading.value = false
  }
}

function onGrantFilterChange() {
  grantsPage.value = 1
  void loadGrants()
}

async function loadOverview() {
  const res = await lotteryApi.overview()
  config.value = res.config
  todayDay.value = res.today_day
  operators.value = res.operators
  stats.value = {
    ...res.stats,
    bonus_draws_remaining_total: res.stats.bonus_draws_remaining_total ?? 0,
  }
  savedPrizes.value = res.prizes
  resetDraft()
}

async function loadDraws() {
  drawsLoading.value = true
  try {
    const res = await lotteryApi.draws({
      lottery_day: filterDay.value || undefined,
      status: filterStatus.value,
      prize_type: filterType.value,
      q: filterQuery.value.trim() || undefined,
      page: drawsPage.value,
      page_size: drawsPageSize,
    })
    draws.value = res.items
    drawsTotal.value = res.total
  } finally {
    drawsLoading.value = false
  }
}

function onFilterChange() {
  drawsPage.value = 1
  void loadDraws()
}

async function loadAll() {
  loading.value = true
  try {
    await Promise.all([loadOverview(), loadDraws(), loadGrants()])
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadAll()
})
</script>

<style scoped>
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.kpi-card {
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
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
  font-size: 20px;
  font-weight: 700;
  color: var(--app-text);
}

.kpi-val.warn {
  color: var(--el-color-warning);
}

.kpi-sub {
  font-size: 12px;
  color: var(--app-text-muted);
}

.diff-out {
  color: var(--el-color-danger);
}

.amt-in {
  color: var(--el-color-success);
}

.panel {
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: 12px;
  padding: 16px;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 12px;
}

.section-title {
  font-size: 15px;
  font-weight: 600;
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.prize-edit-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.slot-card {
  border: 1px solid var(--app-border);
  border-radius: 12px;
  padding: 12px;
  background: var(--app-bg-subtle);
  transition: border-color 0.15s ease, background 0.15s ease;
}

.slot-card.is-enabled {
  border-color: var(--el-color-primary-light-5);
  background: var(--app-bg-panel);
}

.sc-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--app-border);
}

.sc-index {
  font-size: 13px;
  font-weight: 600;
}

.sc-prob {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  padding: 1px 6px;
  border-radius: 999px;
}

.sc-fields {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sc-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sc-row label {
  flex: none;
  width: 52px;
  font-size: 12px;
  color: var(--app-text-muted);
}

.sc-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 2px;
}

.filter-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.pager-wrap {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

.redeem-summary {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  font-size: 13px;
  line-height: 1.7;
}

.spacer {
  flex: 1;
}

.muted {
  color: var(--app-text-muted);
}

.small {
  font-size: 12px;
}

.mono {
  font-variant-numeric: tabular-nums;
}

.ml6 {
  margin-left: 6px;
}

.ml8 {
  margin-left: 8px;
}

.mt4 {
  margin-top: 4px;
}

.mb12 {
  margin-bottom: 12px;
}

@media (max-width: 1200px) {
  .prize-edit-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .prize-edit-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
