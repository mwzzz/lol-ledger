<template>
  <div class="pos-workbench">
    <!-- 玩家库主工作区 -->
    <div class="pos-main-pane">
      <!-- 记账清包多房工作台（仅开启记账模式时显示） -->
      <SettleWorkbench
        v-if="settleModeEnabled"
        ref="settleWorkbenchRef"
        :stake-cents="settleStakeCents"
        :tea-cents="lastTeaCents"
        @settled="onSettled"
      />

      <!-- 顶部标题与批量操作 -->
      <div class="wb-head">
        <div class="wb-title-group">
          <h1 class="wb-title">玩家库</h1>
          <div class="wb-metrics">
            <span>玩家 <b>{{ total }}</b></span>
            <span class="sep">·</span>
            <span>净押金 <b>¥{{ formatCents(totalDeposit) }}</b></span>
            <span class="metric-breakdown">
              （正余额 <b class="pos-val">¥{{ formatCents(positiveDeposit) }}</b>
              <span class="sep">/</span>
              <button
                type="button"
                class="neg-link"
                title="点击筛选所有欠费玩家"
                @click="selectLevel('negative')"
              >
                欠费 <b>¥{{ formatCents(negativeDeposit) }}</b> · {{ negativeCount }}人
              </button>）
            </span>
            <template v-if="totalBonus > 0">
              <span class="sep">·</span>
              <span>赠金 <b class="bonus-val">¥{{ formatCents(totalBonus) }}</b></span>
            </template>
          </div>
        </div>

        <div class="wb-actions">
          <el-button
            v-if="auth.isAdmin"
            size="small"
            :icon="Delete"
            @click="deletedVisible = true"
          >
            回收站
          </el-button>
          <el-button size="small" :icon="Upload" @click="importVisible = true">导入</el-button>
          <el-button size="small" :icon="Download" :loading="exporting" @click="exportPlayers">
            导出
          </el-button>
          <el-button size="small" type="primary" :icon="Plus" @click="openCreate">
            新增玩家
          </el-button>
        </div>
      </div>

      <!-- 搜索与筛选条 -->
      <div class="wb-filters">
        <div class="pos-search-box">
          <el-icon class="ps-icon"><Search /></el-icon>
          <input
            ref="searchInputRef"
            v-model="keyword"
            type="text"
            class="ps-input"
            placeholder="搜游戏名、段位或备注…"
            autocomplete="off"
            @keydown.enter="reload"
            @keydown.esc="clearKeyword"
          />
          <button v-if="keyword" type="button" class="ps-clear" @click="clearKeyword">×</button>
          <kbd v-else class="pos-kbd ps-kbd desktop-only">/</kbd>
        </div>

        <div class="pos-seg" role="group" aria-label="押金状态筛选">
          <button
            v-for="opt in levelOptions"
            :key="opt.value"
            type="button"
            class="pos-seg-btn"
            :class="{ active: level === opt.value }"
            @click="selectLevel(opt.value)"
          >
            <span v-if="opt.dot" class="seg-dot" :class="opt.dot"></span>
            {{ opt.label }}
          </button>
        </div>

        <el-select
          v-model="blacklisted"
          size="small"
          style="width: 112px"
          @change="reload"
        >
          <el-option label="全部状态" value="" />
          <el-option label="正常玩家" value="normal" />
          <el-option label="仅黑名单" value="only" />
        </el-select>

        <el-button
          size="small"
          :type="onlyCheckin ? 'success' : 'default'"
          :plain="!onlyCheckin"
          @click="toggleOnlyCheckin"
        >
          {{ onlyCheckin ? '✓ 已报名签到' : '已报名签到' }}
        </el-button>

        <el-button
          size="small"
          :type="onlyMissingAccount ? 'warning' : 'default'"
          :plain="!onlyMissingAccount"
          @click="toggleOnlyMissingAccount"
        >
          {{ onlyMissingAccount ? '✓ 缺段位位置' : '缺段位位置' }}
        </el-button>

        <el-select v-model="sort" size="small" style="width: 132px" @change="reload">
          <el-option label="最近活跃 ↓" value="last_active_desc" />
          <el-option label="总局数 ↓" value="games_played_desc" />
          <el-option label="押金 ↓" value="deposit_desc" />
          <el-option label="押金 ↑" value="deposit_asc" />
          <el-option label="游戏名 ↑" value="game_id_asc" />
        </el-select>

        <el-button size="small" :icon="Refresh" @click="reload">刷新</el-button>
        <div class="spacer desktop-only"></div>
        <span class="threshold-hint desktop-only">
          &lt;¥{{ formatCents(lowCents) }} 不足 · &gt;¥{{ formatCents(highCents) }} 充足
        </span>
      </div>

      <!-- 自定义玩家分组快捷筛选条（按登录账号独立） -->
      <div class="wb-group-bar">
        <span class="wb-group-label">我的分组：</span>
        <button
          v-for="g in playerGroups"
          :key="g.id"
          type="button"
          class="wb-group-chip"
          :class="{ 'is-active': activeGroupId === g.id }"
          @click="toggleGroupFilter(g.id)"
        >
          <span>{{ g.name }}</span>
          <span class="wb-group-cnt">{{ g.count }}</span>
        </button>
        <button
          type="button"
          class="wb-group-chip is-manage"
          @click="groupsDialogVisible = true"
        >
          {{ playerGroups.length ? '管理分组' : '+ 新建快捷分组' }}
        </button>
      </div>

      <div v-if="level === 'negative'" class="negative-summary">
        <span class="ns-dot"></span>
        <span>当前筛选共 <b>{{ total }}</b> 人欠费</span>
        <span class="sep">·</span>
        <span>现金欠款合计 <b class="ns-amount">¥{{ formatCents(depositSumCents) }}</b></span>
        <span class="ns-hint muted">按现金押金 &lt; 0 统计（含赠金未抵现金部分），随上方状态与搜索联动</span>
      </div>

      <!-- 桌面端：高密度定制玩家列表 -->
      <div
        v-loading="loading"
        class="pos-list-panel panel desktop-only"
      >
        <div class="pl-header">
          <span class="col-player">玩家 / 备注</span>
          <span class="col-balance">账户余额</span>
          <span class="col-games">局数</span>
          <span class="col-active">最近活跃</span>
          <span class="col-ops">押金操作</span>
        </div>

        <div v-if="rows.length" class="pl-body">
          <div
            v-for="row in rows"
            :key="row.id"
            class="pl-row"
            :class="{ 'is-black': row.is_blacklisted }"
            @dblclick="openLedger(row)"
          >
            <!-- 玩家信息列 -->
            <div class="col-player">
              <div class="p-primary">
                <button
                  type="button"
                  class="p-name-btn"
                  title="点击查看押金与场次流水"
                  @click="openLedger(row)"
                >
                  {{ row.game_id }}
                </button>
                <span v-if="row.account" class="p-rank">{{ row.account }}</span>
                <el-tag
                  v-if="row.custom_tea_cents !== null && row.custom_tea_cents !== undefined"
                  type="warning"
                  size="small"
                  effect="plain"
                >
                  茶水 ¥{{ formatCents(row.custom_tea_cents) }}
                </el-tag>
                <el-tag
                  v-if="row.checkin_enrolled"
                  type="success"
                  size="small"
                  effect="plain"
                >
                  签到
                </el-tag>
                <el-tag v-if="row.is_blacklisted" type="danger" size="small" effect="dark">
                  黑名单
                </el-tag>
              </div>
              <div class="p-secondary">
                <span v-if="row.remark" class="p-remark">{{ row.remark }} · </span>
                <span>创建 {{ row.creator?.display_name || '-' }}</span>
              </div>
            </div>

            <!-- 余额列 -->
            <div class="col-balance">
              <DepositBadge
                :cents="row.balance_cents"
                :deposit-cents="row.deposit_cents"
                :bonus-cents="row.bonus_cents"
                :level="row.deposit_level"
              />
            </div>

            <!-- 局数列 -->
            <div class="col-games mono">{{ row.games_played }}</div>

            <!-- 最近活跃列 -->
            <div class="col-active">
              <el-tooltip :content="formatFull(row.last_active_at)" placement="top">
                <span class="muted">{{ relative(row.last_active_at) }}</span>
              </el-tooltip>
            </div>

            <!-- 收银操作列 -->
            <div class="col-ops">
              <button
                type="button"
                class="cash-btn add"
                @click="openDeposit(row, 'add')"
              >
                + 加押
              </button>
              <button
                type="button"
                class="cash-btn refund"
                @click="openDeposit(row, 'refund')"
              >
                退押
              </button>
              <button
                type="button"
                class="cash-btn"
                @click="openTransfer(row)"
              >
                划押
              </button>
              <el-dropdown trigger="click" @command="(cmd: string) => onMoreCommand(cmd, row)">
                <button type="button" class="cash-btn more" aria-label="更多操作">
                  <span>更多操作</span>
                  <el-icon class="more-caret"><ArrowDown /></el-icon>
                </button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="ledger">查看流水</el-dropdown-item>
                    <el-dropdown-item command="portal-code">玩家查询码</el-dropdown-item>
                    <el-dropdown-item
                      command="checkin"
                      :disabled="!row.checkin_enrolled && row.custom_tea_cents !== null"
                    >
                      {{
                        row.checkin_enrolled
                          ? '取消签到资格'
                          : row.custom_tea_cents !== null
                            ? '专属茶水不可参与签到'
                            : '加入签到活动'
                      }}
                    </el-dropdown-item>
                    <el-dropdown-item command="edit">编辑资料</el-dropdown-item>
                    <el-dropdown-item command="bonus">加赠金</el-dropdown-item>
                    <el-dropdown-item
                      v-if="auth.isAdmin && row.bonus_cents > 0"
                      command="delete-bonus"
                    >
                      删除剩余赠金
                    </el-dropdown-item>
                    <el-dropdown-item command="blacklist" divided>
                      {{ row.is_blacklisted ? '移出黑名单' : '加入黑名单' }}
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-for="(g, gIdx) in playerGroups"
                      :key="g.id"
                      :command="`group:${g.id}`"
                      :divided="gIdx === 0"
                    >
                      {{ g.player_ids.includes(row.id) ? `移出「${g.name}」` : `加入「${g.name}」` }}
                    </el-dropdown-item>
                    <el-dropdown-item v-if="!playerGroups.length" command="group-manage" divided>
                      新建玩家分组…
                    </el-dropdown-item>
                    <el-dropdown-item v-if="auth.isAdmin" command="delete">
                      删除玩家
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </div>
        </div>

        <div v-else-if="!loading" class="empty-hint">
          {{
            keyword || level || blacklisted || onlyCheckin || onlyMissingAccount || activeGroupId
              ? '没有匹配筛选条件的玩家'
              : '还没有玩家，点右上角「新增玩家」开始'
          }}
        </div>

        <div class="pl-footer">
          <el-pagination
            v-model:current-page="page"
            v-model:page-size="pageSize"
            :total="total"
            :page-sizes="[20, 50, 100]"
            layout="total, sizes, prev, pager, next"
            @current-change="load"
            @size-change="reload"
          />
        </div>
      </div>

      <!-- 移动端：紧凑触控卡片列表 -->
      <div v-loading="loading" class="mobile-only m-player-list">
        <div v-for="row in rows" :key="row.id" class="m-card" @click="openLedger(row)">
          <div class="mc-top">
            <div class="mc-who">
              <div class="mc-name">
                <span>{{ row.game_id }}</span>
                <span v-if="row.account" class="p-rank">{{ row.account }}</span>
                <el-tag
                  v-if="row.custom_tea_cents !== null && row.custom_tea_cents !== undefined"
                  type="warning"
                  size="small"
                  effect="plain"
                >
                  茶水 ¥{{ formatCents(row.custom_tea_cents) }}
                </el-tag>
                <el-tag v-if="row.checkin_enrolled" type="success" size="small" effect="plain">
                  签到
                </el-tag>
                <el-tag v-if="row.is_blacklisted" type="danger" size="small" effect="dark">黑名单</el-tag>
              </div>
              <div class="mc-meta">
                <span>{{ row.games_played }} 局</span>
                <span>· {{ relative(row.last_active_at) }}</span>
                <span v-if="row.remark">· {{ row.remark }}</span>
              </div>
            </div>
            <DepositBadge
              :cents="row.balance_cents"
              :deposit-cents="row.deposit_cents"
              :bonus-cents="row.bonus_cents"
              :level="row.deposit_level"
            />
          </div>
          <div class="mc-actions" @click.stop>
            <button type="button" class="cash-btn add" @click="openDeposit(row, 'add')">+ 加押</button>
            <button type="button" class="cash-btn refund" @click="openDeposit(row, 'refund')">退押</button>
            <button type="button" class="cash-btn" @click="openTransfer(row)">划押</button>
            <el-dropdown trigger="click" @command="(cmd: string) => onMoreCommand(cmd, row)">
              <button type="button" class="cash-btn more">
                <span>更多操作</span>
                <el-icon class="more-caret"><ArrowDown /></el-icon>
              </button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="ledger">查看流水</el-dropdown-item>
                  <el-dropdown-item command="portal-code">玩家查询码</el-dropdown-item>
                  <el-dropdown-item
                    command="checkin"
                    :disabled="!row.checkin_enrolled && row.custom_tea_cents !== null"
                  >
                    {{
                      row.checkin_enrolled
                        ? '取消签到资格'
                        : row.custom_tea_cents !== null
                          ? '专属茶水不可参与签到'
                          : '加入签到活动'
                    }}
                  </el-dropdown-item>
                  <el-dropdown-item command="edit">编辑资料</el-dropdown-item>
                  <el-dropdown-item command="bonus">加赠金</el-dropdown-item>
                  <el-dropdown-item
                    v-if="auth.isAdmin && row.bonus_cents > 0"
                    command="delete-bonus"
                  >
                    删除剩余赠金
                  </el-dropdown-item>
                  <el-dropdown-item command="blacklist" divided>
                    {{ row.is_blacklisted ? '移出黑名单' : '加入黑名单' }}
                  </el-dropdown-item>
                  <el-dropdown-item
                    v-for="(g, gIdx) in playerGroups"
                    :key="g.id"
                    :command="`group:${g.id}`"
                    :divided="gIdx === 0"
                  >
                    {{ g.player_ids.includes(row.id) ? `移出「${g.name}」` : `加入「${g.name}」` }}
                  </el-dropdown-item>
                  <el-dropdown-item v-if="!playerGroups.length" command="group-manage" divided>
                    新建玩家分组…
                  </el-dropdown-item>
                  <el-dropdown-item v-if="auth.isAdmin" command="delete">删除玩家</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </div>

        <div v-if="!loading && !rows.length" class="empty-hint">暂无匹配玩家</div>

        <div class="m-pager">
          <el-pagination
            v-model:current-page="page"
            v-model:page-size="pageSize"
            :total="total"
            layout="total, prev, pager, next"
            small
            @current-change="load"
          />
        </div>
      </div>
    </div>

    <!-- 业务弹窗与流水抽屉 -->
    <PlayerFormDialog v-model="formVisible" :player="editing" @saved="onSaved" />
    <PlayerImportDialog v-model="importVisible" @saved="onSaved" />
    <PlayerPortalCodeDialog v-model="portalCodeVisible" :player="active" />
    <DepositDialog
      v-model="depositVisible"
      :player="active"
      :mode="depositMode"
      @saved="onPlayerChanged"
    />
    <TransferDialog
      v-model="transferVisible"
      :player="active"
      :default-amount-cents="defaultTransferCents"
      @saved="onTransferSaved"
    />
    <PlayerLedgerDrawer v-model="ledgerVisible" :player="active" @changed="onSaved" />
    <DeletedPlayersDialog
      v-if="auth.isAdmin"
      v-model="deletedVisible"
      @restored="onSaved"
    />
    <PlayerGroupsDialog
      v-model="groupsDialogVisible"
      :groups="playerGroups"
      :initial-group-id="activeGroupId"
      @changed="onGroupsChanged"
    />
  </div>
</template>

<script setup lang="ts">
import {
  ArrowDown,
  Delete,
  Download,
  Plus,
  Refresh,
  Search,
  Upload,
} from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { moneyApi, overviewApi, playerApi, playerGroupApi, settingsApi } from '@/api'
import type { PlayerGroup, PlayerRow } from '@/api/types'
import DepositBadge from '@/components/common/DepositBadge.vue'
import DeletedPlayersDialog from '@/components/players/DeletedPlayersDialog.vue'
import DepositDialog from '@/components/players/DepositDialog.vue'
import PlayerFormDialog from '@/components/players/PlayerFormDialog.vue'
import PlayerGroupsDialog from '@/components/players/PlayerGroupsDialog.vue'
import PlayerImportDialog from '@/components/players/PlayerImportDialog.vue'
import PlayerLedgerDrawer from '@/components/players/PlayerLedgerDrawer.vue'
import PlayerPortalCodeDialog from '@/components/PlayerPortalCodeDialog.vue'
import TransferDialog from '@/components/players/TransferDialog.vue'
import SettleWorkbench from '@/components/workbench/SettleWorkbench.vue'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'
import { formatFull, relative } from '@/utils/datetime'
import { formatCents } from '@/utils/money'

const app = useAppStore()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const VALID_LEVELS = ['', 'negative', 'low', 'warn', 'safe'] as const
type LevelFilter = (typeof VALID_LEVELS)[number]

function parseLevel(val: unknown): LevelFilter {
  return typeof val === 'string' && (VALID_LEVELS as readonly string[]).includes(val)
    ? (val as LevelFilter)
    : ''
}

const levelOptions: { value: LevelFilter; label: string; dot?: string }[] = [
  { value: '', label: '全部' },
  { value: 'negative', label: '欠费', dot: 'low' },
  { value: 'low', label: '不足', dot: 'low' },
  { value: 'warn', label: '偏低', dot: 'warn' },
  { value: 'safe', label: '充足', dot: 'safe' },
]

const searchInputRef = ref<HTMLInputElement | null>(null)
const rows = ref<PlayerRow[]>([])
const total = ref(0)
const depositSumCents = ref(0)
const page = ref(1)
const pageSize = ref(50)
const keyword = ref(typeof route.query.keyword === 'string' ? route.query.keyword : '')
const level = ref<LevelFilter>(parseLevel(route.query.level))
const sort = ref('last_active_desc')
const blacklisted = ref<'' | 'only' | 'normal'>('')
const onlyCheckin = ref(false)
const onlyMissingAccount = ref(route.query.missing_account === '1')
const playerGroups = ref<PlayerGroup[]>([])
const activeGroupId = ref<number | null>(null)
const groupsDialogVisible = ref(false)
const loading = ref(false)

const totalDeposit = ref(0)
const positiveDeposit = ref(0)
const negativeDeposit = ref(0)
const negativeCount = ref(0)
const totalBonus = ref(0)
const lowCents = ref(3000)
const highCents = ref(6000)
const lastTeaCents = ref(200)
const settleModeEnabled = ref(false)
const settleStakeCents = ref(3000)
const settleWorkbenchRef = ref<{
  refreshTables: () => Promise<void>
} | null>(null)

const formVisible = ref(false)
const importVisible = ref(false)
const exporting = ref(false)
const depositVisible = ref(false)
const transferVisible = ref(false)
const ledgerVisible = ref(false)
const deletedVisible = ref(false)
const portalCodeVisible = ref(false)
const editing = ref<PlayerRow | null>(null)
const active = ref<PlayerRow | null>(null)
const depositMode = ref<'add' | 'refund' | 'bonus'>('add')

const defaultTransferCents = computed(() => lastTeaCents.value * 10)

function selectLevel(next: LevelFilter) {
  if (level.value === next) return
  level.value = next
  reload()
}

function toggleOnlyCheckin() {
  onlyCheckin.value = !onlyCheckin.value
  reload()
}

function toggleOnlyMissingAccount() {
  onlyMissingAccount.value = !onlyMissingAccount.value
  reload()
}

function toggleGroupFilter(groupId: number) {
  activeGroupId.value = activeGroupId.value === groupId ? null : groupId
  reload()
}

async function loadGroups() {
  try {
    const list = await playerGroupApi.list()
    playerGroups.value = list
    if (activeGroupId.value && !list.some((g) => g.id === activeGroupId.value)) {
      activeGroupId.value = null
      reload()
    }
  } catch {
    playerGroups.value = []
  }
}

function onGroupsChanged(next: PlayerGroup[]) {
  playerGroups.value = next
  if (activeGroupId.value && !next.some((g) => g.id === activeGroupId.value)) {
    activeGroupId.value = null
    reload()
  } else if (activeGroupId.value) {
    void load()
  }
}

async function toggleGroupMember(groupId: number, row: PlayerRow) {
  const grp = playerGroups.value.find((g) => g.id === groupId)
  if (!grp) return
  const exists = grp.player_ids.includes(row.id)
  const updated = exists
    ? await playerGroupApi.removeMember(groupId, row.id)
    : await playerGroupApi.addMember(groupId, row.id)
  playerGroups.value = playerGroups.value.map((g) => (g.id === updated.id ? updated : g))
  ElMessage.success(
    exists ? `已将「${row.game_id}」移出「${grp.name}」` : `已将「${row.game_id}」加入「${grp.name}」`,
  )
  if (activeGroupId.value === groupId) {
    void load()
  }
}

function clearKeyword() {
  if (!keyword.value) return
  keyword.value = ''
  reload()
}

let searchTimer: number | undefined

async function load() {
  loading.value = true
  try {
    const data = await playerApi.list({
      keyword: keyword.value.trim(),
      level: level.value || undefined,
      sort: sort.value,
      blacklisted:
        blacklisted.value === 'only'
          ? true
          : blacklisted.value === 'normal'
            ? false
            : undefined,
      checkin_enrolled: onlyCheckin.value ? true : undefined,
      missing_account: onlyMissingAccount.value ? true : undefined,
      group_id: activeGroupId.value || undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    rows.value = data.items
    total.value = data.total
    depositSumCents.value = data.deposit_sum_cents ?? 0
  } finally {
    loading.value = false
  }
}

async function loadSummary() {
  try {
    const data = await overviewApi.get()
    totalDeposit.value = data.total_deposit_cents
    positiveDeposit.value = data.positive_deposit_cents ?? Math.max(0, data.total_deposit_cents)
    negativeDeposit.value = data.negative_deposit_cents ?? 0
    negativeCount.value = data.negative_player_count ?? 0
    totalBonus.value = data.total_bonus_cents || 0
    lowCents.value = data.deposit_low_cents
    highCents.value = data.deposit_high_cents
  } catch {
    /* ignore */
  }
}

async function loadTeaCents() {
  try {
    const settings = await settingsApi.get()
    if (Number.isFinite(settings.last_tea_cents)) {
      lastTeaCents.value = settings.last_tea_cents
    }
    settleModeEnabled.value = Boolean(settings.settle_mode_enabled)
    if (Number.isFinite(settings.settle_stake_cents)) {
      settleStakeCents.value = Number(settings.settle_stake_cents)
    }
  } catch {
    /* ignore */
  }
}

function reload() {
  page.value = 1
  void load()
}

async function exportPlayers() {
  exporting.value = true
  try {
    const { blob, filename } = await playerApi.exportFile()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  } catch {
    /* handled by interceptor */
  } finally {
    exporting.value = false
  }
}

function openCreate() {
  editing.value = null
  formVisible.value = true
}

function openEdit(row: PlayerRow) {
  editing.value = row
  formVisible.value = true
}

function openDeposit(row: PlayerRow, mode: 'add' | 'refund' | 'bonus') {
  active.value = row
  depositMode.value = mode
  depositVisible.value = true
}

function openTransfer(row: PlayerRow) {
  active.value = row
  transferVisible.value = true
}

function openLedger(row: PlayerRow) {
  active.value = row
  ledgerVisible.value = true
}

function openPortalCode(row: PlayerRow) {
  active.value = row
  portalCodeVisible.value = true
}

function onMoreCommand(cmd: string, row: PlayerRow) {
  if (cmd === 'ledger') openLedger(row)
  else if (cmd === 'portal-code') openPortalCode(row)
  else if (cmd === 'checkin') void toggleCheckinEnrolled(row)
  else if (cmd === 'edit') openEdit(row)
  else if (cmd === 'bonus') openDeposit(row, 'bonus')
  else if (cmd === 'delete-bonus') void deleteBonus(row)
  else if (cmd === 'blacklist') void toggleBlacklist(row)
  else if (cmd === 'group-manage') groupsDialogVisible.value = true
  else if (cmd.startsWith('group:')) void toggleGroupMember(Number(cmd.slice(6)), row)
  else if (cmd === 'delete') void remove(row)
}

function syncAllStats() {
  void loadSummary()
  void app.refreshToday()
  void app.refreshMyShift()
}

function onSaved() {
  reload()
  syncAllStats()
  void settleWorkbenchRef.value?.refreshTables()
}

function onTransferSaved() {
  reload()
  syncAllStats()
  void settleWorkbenchRef.value?.refreshTables()
}

function onSettled() {
  void load()
  syncAllStats()
}

function onPlayerChanged(player: PlayerRow) {
  const index = rows.value.findIndex((item) => item.id === player.id)
  if (index >= 0) rows.value[index] = player
  if (active.value?.id === player.id) active.value = player
  if (level.value === 'negative' || (onlyMissingAccount.value && Boolean(player.account?.trim()))) {
    void load()
  }
  syncAllStats()
  void settleWorkbenchRef.value?.refreshTables()
}

async function toggleCheckinEnrolled(row: PlayerRow) {
  const next = !row.checkin_enrolled
  if (!next) {
    try {
      await ElMessageBox.confirm(
        `取消「${row.game_id}」的频道签到资格？取消后不再统计连续打卡与自动发奖（已发奖励不变），以后重新加入将从新报名日起算。`,
        '取消签到资格',
        { confirmButtonText: '确认取消', cancelButtonText: '保留', type: 'warning' },
      )
    } catch {
      return
    }
  }
  const updated = await playerApi.update(row.id, { checkin_enrolled: next })
  onPlayerChanged(updated)
  ElMessage.success(next ? `已为「${row.game_id}」打上参与签到标记（今日起算）` : `已取消「${row.game_id}」的签到资格`)
  if (onlyCheckin.value && !next) reload()
}

async function toggleBlacklist(row: PlayerRow) {
  const next = !row.is_blacklisted
  try {
    await ElMessageBox.confirm(
      next
        ? `将「${row.game_id}」加入黑名单？加入后不能开游戏。`
        : `将「${row.game_id}」移出黑名单？`,
      next ? '加入黑名单' : '移出黑名单',
      { confirmButtonText: '确定', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  await playerApi.update(row.id, { is_blacklisted: next })
  ElMessage.success(next ? '已加入黑名单' : '已移出黑名单')
  reload()
}

async function deleteBonus(row: PlayerRow) {
  const cents = row.bonus_cents || 0
  if (cents <= 0) {
    ElMessage.warning('该玩家当前没有赠金')
    return
  }
  let note = ''
  try {
    const result = await ElMessageBox.prompt(
      `将删除「${row.game_id}」全部剩余赠金 ¥${formatCents(cents)}` +
        '（只清赠金、不动现金押金）。常用于误把加押金点成加赠金、且已被茶水消耗无法单笔撤销的收尾。请填写原因。',
      '删除赠金',
      {
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
        inputPlaceholder: '删除原因（记入流水备注）',
        type: 'warning',
      },
    )
    note = (result.value || '').trim()
  } catch {
    return
  }
  const res = await moneyApi.deleteBonus(row.id, note)
  onPlayerChanged(res.player)
  ElMessage.success('已删除该玩家剩余赠金')
}

async function remove(row: PlayerRow) {
  try {
    await ElMessageBox.confirm(
      `确定删除玩家「${row.game_id}」？押金必须为 0，历史流水会保留但不再显示。`,
      '删除玩家',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  await playerApi.remove(row.id)
  ElMessage.success('已删除')
  reload()
  void loadSummary()
}

watch(keyword, () => {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(reload, 320)
})

watch(
  () => route.query.keyword,
  (value) => {
    const text = typeof value === 'string' ? value : ''
    if (text !== keyword.value) keyword.value = text
  },
)

watch(
  () => route.query.level,
  (value) => {
    const next = parseLevel(value)
    if (next !== level.value) {
      level.value = next
      reload()
    }
  },
)

watch(
  () => route.query.missing_account,
  (value) => {
    const next = value === '1'
    if (next !== onlyMissingAccount.value) {
      onlyMissingAccount.value = next
      reload()
    }
  },
)

watch(
  () => app.posFocusSearchTick,
  async () => {
    await nextTick()
    searchInputRef.value?.focus()
    searchInputRef.value?.select()
  },
)

function handleQueryAction() {
  if (route.query.import === '1') {
    importVisible.value = true
    router.replace({ name: 'pos' })
  }
}

watch(
  () => route.query.import,
  () => handleQueryAction(),
)

watch(
  () => app.sessionTick,
  () => {
    void load()
    void loadSummary()
    void settleWorkbenchRef.value?.refreshTables()
  },
)

watch(
  () => app.playerTick,
  () => {
    void load()
    void loadSummary()
    void settleWorkbenchRef.value?.refreshTables()
  },
)

onMounted(async () => {
  await Promise.all([load(), loadSummary(), loadTeaCents(), loadGroups()])
  handleQueryAction()
})
</script>

<style scoped>
.pos-workbench {
  flex: 1;
  display: flex;
  justify-content: center;
  min-height: calc(100vh - 42px);
}

.pos-main-pane {
  width: 100%;
  max-width: 1440px;
  min-width: 0;
  padding: 20px 24px 48px;
  display: flex;
  flex-direction: column;
}

.wb-group-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.wb-group-label {
  font-size: 12px;
  color: var(--app-text-muted);
  flex: none;
}

.wb-group-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  color: var(--app-text-main);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.14s ease;
}

.wb-group-chip:hover {
  border-color: var(--app-primary);
  color: var(--app-primary);
}

.wb-group-chip.is-active {
  background: var(--app-primary);
  border-color: var(--app-primary);
  color: #fff;
  font-weight: 600;
}

.wb-group-chip.is-active .wb-group-cnt {
  color: rgba(255, 255, 255, 0.85);
}

.wb-group-cnt {
  font-size: 11px;
  color: var(--app-text-muted);
  font-variant-numeric: tabular-nums;
}

.wb-group-chip.is-manage {
  border-style: dashed;
  color: var(--app-text-muted);
  background: transparent;
}

.wb-group-chip.is-manage:hover {
  color: var(--app-primary);
  border-color: var(--app-primary);
}

.wb-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.wb-title-group {
  display: flex;
  align-items: baseline;
  gap: 12px;
  flex-wrap: wrap;
}

.wb-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.wb-metrics {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12.5px;
  color: var(--app-text-muted);
}

.wb-metrics b {
  color: var(--app-text-main);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.wb-metrics .bonus-val {
  color: var(--app-primary);
}

.wb-metrics .metric-breakdown {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.wb-metrics .pos-val {
  color: var(--el-color-success);
}

.wb-metrics .neg-link {
  border: none;
  background: transparent;
  padding: 0;
  font: inherit;
  color: var(--el-color-danger);
  cursor: pointer;
}

.wb-metrics .neg-link b {
  color: var(--el-color-danger);
}

.wb-metrics .neg-link:hover {
  text-decoration: underline;
}

.wb-metrics .sep {
  color: var(--app-border-strong);
}

.wb-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.negative-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  margin-bottom: 10px;
  padding: 9px 14px;
  border: 1px solid rgba(245, 108, 108, 0.35);
  border-radius: var(--app-radius-md);
  background: rgba(245, 108, 108, 0.08);
  font-size: 13px;
}

.negative-summary b {
  font-variant-numeric: tabular-nums;
}

.ns-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--el-color-danger);
  flex: none;
}

.ns-amount {
  color: var(--el-color-danger);
  font-weight: 700;
}

.ns-hint {
  font-size: 12px;
}

.wb-filters {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.pos-search-box {
  position: relative;
  display: inline-flex;
  align-items: center;
  width: 248px;
  height: 30px;
  padding: 0 8px 0 10px;
  border-radius: var(--app-radius-sm);
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-panel);
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.pos-search-box:focus-within {
  border-color: var(--app-primary);
  box-shadow: 0 0 0 3px var(--app-primary-ring);
}

.ps-icon {
  color: var(--app-text-muted);
  font-size: 14px;
  margin-right: 6px;
  flex: none;
}

.ps-input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  color: var(--app-text-main);
  font: inherit;
  font-size: 13px;
}

.ps-input::placeholder {
  color: var(--app-text-faint);
}

.ps-clear {
  border: none;
  background: transparent;
  color: var(--app-text-muted);
  font-size: 15px;
  cursor: pointer;
  padding: 0 2px;
}

.seg-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.seg-dot.low {
  background: var(--el-color-danger);
}

.seg-dot.warn {
  background: var(--el-color-warning);
}

.seg-dot.safe {
  background: var(--el-color-success);
}

.threshold-hint {
  font-size: 11.5px;
  color: var(--app-text-muted);
  font-variant-numeric: tabular-nums;
}

/* 桌面端高密度收银列表 */
.pos-list-panel {
  display: flex;
  flex-direction: column;
}

.pl-header,
.pl-row {
  display: grid;
  grid-template-columns: minmax(220px, 1fr) 186px 76px 104px 268px;
  align-items: center;
  gap: 12px;
  padding: 0 16px;
}

.pl-header {
  height: 36px;
  background: var(--app-bg-subtle);
  border-bottom: 1px solid var(--app-border);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--app-text-muted);
  letter-spacing: 0.02em;
}

.pl-header .col-balance,
.pl-header .col-games,
.pl-header .col-ops {
  text-align: right;
}

.pl-row {
  padding-top: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--app-border);
  transition: background-color 0.12s ease;
}

.pl-row:last-child {
  border-bottom: none;
}

.pl-row:hover {
  background: var(--app-bg-hover);
}

.pl-row.is-black {
  opacity: 0.68;
}

.col-player {
  min-width: 0;
}

.p-primary {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.p-name-btn {
  padding: 0;
  border: none;
  background: transparent;
  color: var(--app-text-main);
  font: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: left;
}

.p-name-btn:hover {
  color: var(--app-primary);
  text-decoration: underline;
}

.p-rank {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  font-size: 11px;
  color: var(--app-text-muted);
  white-space: nowrap;
}

.p-secondary {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--app-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.col-balance {
  text-align: right;
}

.col-games {
  text-align: right;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.col-active {
  font-size: 12px;
}

.col-ops {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}

.cash-btn {
  height: 26px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  color: var(--el-text-color-regular);
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.12s ease;
}

.cash-btn:hover {
  border-color: var(--app-border-strong);
  color: var(--app-text-main);
  background: var(--app-bg-hover);
}

.cash-btn.add {
  border-color: rgba(52, 211, 153, 0.35);
  background: var(--app-success-soft);
  color: var(--el-color-success);
  font-weight: 600;
}

.cash-btn.add:hover {
  border-color: var(--el-color-success);
}

.cash-btn.refund:hover {
  border-color: var(--el-color-warning);
  color: var(--el-color-warning);
}

.cash-btn.more {
  padding: 0 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
}

.more-caret {
  font-size: 11px;
}

.pl-footer {
  display: flex;
  justify-content: flex-end;
  padding: 10px 14px;
  border-top: 1px solid var(--app-border);
  background: var(--app-bg-panel);
}

@media (max-width: 768px) {
  .pos-main-pane {
    padding: 12px 12px 24px;
  }

  .pos-search-box {
    flex: 1 1 100%;
    width: 100%;
  }

  .m-card {
    padding: 12px;
    border-radius: var(--app-radius-md);
    border: 1px solid var(--app-border);
    background: var(--app-bg-panel);
  }

  .m-card + .m-card {
    margin-top: 8px;
  }

  .mc-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 8px;
  }

  .mc-name {
    display: flex;
    align-items: center;
    gap: 6px;
    font-weight: 650;
    font-size: 14px;
  }

  .mc-meta {
    margin-top: 3px;
    font-size: 11.5px;
    color: var(--app-text-muted);
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .mc-actions {
    display: flex;
    gap: 6px;
    margin-top: 10px;
    flex-wrap: wrap;
  }

  .mc-actions .cash-btn {
    flex: 1;
    height: 30px;
  }

  .mc-actions .cash-btn.more {
    flex: none;
    padding: 0 10px;
  }

  .m-pager {
    display: flex;
    justify-content: center;
    padding-top: 12px;
  }
}
</style>
