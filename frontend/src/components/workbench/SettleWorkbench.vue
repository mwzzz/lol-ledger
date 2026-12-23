<template>
  <section class="panel sw-card">
    <header class="sw-head">
      <div class="sw-head-left">
        <h2 class="sw-title">记账清包工作台</h2>
        <span class="sw-pill">单局本金 ¥{{ formatCents(stakeCents) }}</span>
        <span v-if="skipTea" class="sw-pill warn">纯清包模式 · 不扣茶水 / 不计局数</span>
        <span v-else class="sw-pill muted">默认茶水 ¥{{ formatCents(teaCents) }}/人</span>
      </div>
      <div class="sw-head-actions">
        <el-tooltip
          content="适合先点「开一局」扣过茶水的习惯（按个人记住偏好）：开启后全员不扣任何茶水、不增加局数，只划转 ±本金"
          placement="top"
        >
          <div class="sw-skip-switch">
            <el-switch
              v-model="skipTea"
              size="small"
              active-text="仅清包(不扣茶)"
              :style="{ '--el-switch-on-color': '#e6a23c' }"
            />
          </div>
        </el-tooltip>
        <el-button :type="skipTea ? 'warning' : 'primary'" size="small" @click="openGlobalMatchSettle">
          <el-icon><MagicStick /></el-icon>
          战绩图一键清包
        </el-button>
        <el-button size="small" :loading="loading" @click="loadTables">
          <el-icon><Refresh /></el-icon>
          刷新
        </el-button>
        <el-button size="small" @click="toggleCollapsed">
          <el-icon>
            <ArrowDown v-if="collapsed" />
            <ArrowUp v-else />
          </el-icon>
          {{ collapsed ? '展开' : '收起' }}
        </el-button>
      </div>
    </header>

    <div v-show="!collapsed" v-loading="loading" class="sw-body">
      <div v-if="skipTea" class="sw-skip-banner">
        <span>
          当前为<b>「仅清包（不扣茶水）」</b>模式：全员 0 茶水（含专属茶水）、不增加玩家局数与看板场次，只做 ±¥{{ formatCents(stakeCents) }} 清包划账，请确认已通过【开一局】扣过茶水！
        </span>
      </div>
      <!-- 多房间切换条 -->
      <div class="sw-tabs-bar">
        <div class="sw-tabs">
          <button
            v-for="tbl in tables"
            :key="tbl.id"
            type="button"
            class="sw-tab"
            :class="{ 'is-active': tbl.id === activeTable?.id }"
            @click="selectTable(tbl.id)"
          >
            <span class="sw-tab-name">{{ tbl.name }}</span>
            <span class="sw-tab-count" :class="{ 'is-full': tbl.players.length === 10 }">
              {{ tbl.players.length }}/10
            </span>
          </button>
          <button
            type="button"
            class="sw-tab sw-tab-add"
            :disabled="savingTable"
            @click="createNewTable"
          >
            + 新增房间
          </button>
        </div>

        <el-dropdown v-if="activeTable" trigger="click" @command="onTableCommand">
          <el-button size="small" :disabled="savingTable">
            房间操作
            <el-icon class="el-icon--right"><MoreFilled /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="rename">重命名房间</el-dropdown-item>
              <el-dropdown-item command="clear" :disabled="activePlayers.length === 0">
                清空本房玩家
              </el-dropdown-item>
              <el-dropdown-item command="delete" divided :disabled="tables.length <= 1">
                删除当前房间
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>

      <!-- 房内工具条 -->
      <div v-if="activeTable" class="sw-tools">
        <div class="sw-search">
          <PlayerSelect
            :model-value="searchPickId"
            :exclude-ids="activeTable.player_ids"
            placeholder="搜游戏 ID / 备注加入当前房间（支持免茶水）"
            @change="onSearchPick"
          />
        </div>
        <div class="sw-tool-btns">
          <el-button size="small" @click="lobbyAiVisible = true">识别房间图入房</el-button>
        </div>
      </div>

      <!-- 10 人座位网格 -->
      <div v-if="activeTable && activePlayers.length > 0" class="sw-grid">
        <div
          v-for="player in activePlayers"
          :key="player.id"
          class="sw-seat"
          :class="seatClasses(player.id)"
          @click="toggleWinner(player.id)"
        >
          <div class="sw-seat-actions">
            <button
              type="button"
              class="sw-seat-pkg"
              :class="{ 'is-active': teaOnlySet.has(player.id) }"
              :title="
                skipTea
                  ? teaOnlySet.has(player.id)
                    ? '取消跳过，恢复参与本局清包'
                    : '标为发包/跳过：本局不参与清包划账'
                  : teaOnlySet.has(player.id)
                    ? '取消发包，恢复参与清包'
                    : '标为发包（只扣茶水，不参与清包）'
              "
              :disabled="savingTable"
              @click.stop="toggleTeaOnly(player.id)"
            >
              {{ teaOnlySet.has(player.id) ? (skipTea ? '跳过' : '发包') : '包' }}
            </button>
            <button
              type="button"
              class="sw-seat-remove"
              title="从本房移除（不影响玩家库）"
              :disabled="savingTable"
              @click.stop="removePlayer(player.id)"
            >
              ×
            </button>
          </div>

          <div class="sw-seat-top">
            <span class="sw-seat-name" :title="player.game_id">{{ player.game_id }}</span>
            <span v-if="teaOnlySet.has(player.id)" class="sw-side-tag tea">
              {{ skipTea ? '不参与' : '发包' }}
            </span>
            <span v-else-if="winnerSet.has(player.id)" class="sw-side-tag win">胜方</span>
            <span v-else-if="isReadySettle" class="sw-side-tag loss">败方</span>
          </div>

          <div class="sw-seat-tags">
            <span v-if="player.account" class="sw-seat-rank" :title="player.account">
              {{ player.account }}
            </span>
            <el-tag v-if="player.tea_free" type="success" size="small" effect="plain">
              免茶水
            </el-tag>
            <el-tag
              v-else-if="player.custom_tea_cents !== null"
              type="warning"
              size="small"
              effect="plain"
            >
              专属 ¥{{ formatCents(player.custom_tea_cents) }}
            </el-tag>
            <span v-else class="sw-tea-muted">茶水 ¥{{ formatCents(player.effective_tea_cents) }}</span>
          </div>

          <div class="sw-seat-bottom">
            <span class="sw-balance" :class="{ 'is-neg': player.balance_cents < 0 }">
              ¥{{ formatCents(player.balance_cents) }}
            </span>
            <span
              v-if="teaOnlySet.has(player.id) || winnerSet.has(player.id) || isReadySettle"
              class="sw-net-preview"
              :class="
                teaOnlySet.has(player.id) ? 'tea' : winnerSet.has(player.id) ? 'win' : 'loss'
              "
            >
              {{ previewNetText(player) }}
            </span>
          </div>
        </div>
      </div>

      <div v-else-if="activeTable" class="sw-empty">
        当前「{{ activeTable.name }}」还没有玩家，可在上方搜索加人、传房间图识别入房，或点击下方玩家库右侧的「+ 入房」。
      </div>

      <!-- 底部清包操作条 -->
      <div v-if="activeTable" class="sw-footer">
        <div class="sw-footer-info">
          <span>
            当前 <b>{{ activePlayers.length }}</b>/10 人
          </span>
          <template v-if="teaOnlyIds.length > 0">
            <span class="muted small">
              （记账 {{ settlePlayers.length }} + {{ skipTea ? '跳过' : '发包' }} {{ teaOnlyIds.length }}）
            </span>
          </template>
          <span class="sep">·</span>
          <span>
            已选胜方
            <b :class="{ 'win-ok': isReadySettle }">{{ winnerIds.length }}</b>/{{
              isEvenSettle ? targetWinCount : '-'
            }}
          </span>
          <span v-if="!skipTea && !isFullRoom" class="muted small">
            （还差 {{ 10 - activePlayers.length }} 人，凑满 10 人后即可勾选胜方一键清包）
          </span>
          <span v-else-if="skipTea && settlePlayers.length < 2" class="muted small">
            （纯清包至少需 2 名偶数记账玩家 1V1）
          </span>
          <span v-else-if="settlePlayers.length < 2" class="muted small">
            （至少保留 2 名记账玩家，若全员发包请走顶部「开一局」）
          </span>
          <span v-else-if="!isEvenSettle" class="muted small">
            {{
              skipTea
                ? '（纯清包记账人数需为偶数 2/4/6/8/10，请增减 1 人或标「包」跳过）'
                : '（发包人数需为偶数，请再标 1 人或取消 1 人发包）'
            }}
          </span>
          <span v-else-if="winnerIds.length < targetWinCount" class="muted small">
            （请点选 <b>{{ targetWinCount }} 名胜方</b>，其余 {{ targetWinCount }} 人自动记为败方）
          </span>
          <span v-else class="win-ok small">
            已就绪（{{ scaleLabel }}）：可一键清包结算，清包后继续保留房内玩家
          </span>
        </div>

        <div class="sw-footer-btns">
          <el-button
            size="small"
            :disabled="winnerIds.length === 0 && teaOnlyIds.length === 0"
            @click="clearMarks"
          >
            清空标记
          </el-button>
          <el-button
            :type="skipTea ? 'warning' : 'primary'"
            size="small"
            :disabled="!isReadySettle || savingTable"
            @click="settleOpen = true"
          >
            {{ settleButtonLabel }}
          </el-button>
        </div>
      </div>
    </div>

    <!-- 房内识别房间图入房弹窗 -->
    <el-dialog
      v-model="lobbyAiVisible"
      :title="`识别房间图入房 · ${activeTable?.name || ''}`"
      width="680px"
      :close-on-click-modal="false"
    >
      <AiPlayerRecognition
        :active="lobbyAiVisible"
        :tea-free-keys="[]"
        :tea-fee-cents="teaCents"
        @apply="onApplyLobbyAi"
        @deposited="onLobbyAiDeposited"
      />
    </el-dialog>

    <!-- 房内手动勾选清包弹窗 -->
    <SettleDialog
      v-model="settleOpen"
      :winner-ids="winnerIds"
      :loser-ids="loserIds"
      :tea-only-ids="skipTea ? [] : teaOnlyIds"
      :skip-tea="skipTea"
      @settled="onTableSettled"
    />

    <!-- 战绩图一键清包弹窗 -->
    <MatchSettleDialog
      v-model="matchDialogOpen"
      :active-table-name="activeTable?.name || ''"
      :skip-tea="skipTea"
      :room-players="activePlayers"
      @settled="onGlobalMatchSettled"
    />
  </section>
</template>

<script setup lang="ts">
import { ArrowDown, ArrowUp, MagicStick, MoreFilled, Refresh } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, ref, watch } from 'vue'

import { workbenchApi } from '@/api'
import type { PlayerOption, PlayerRow, SessionRow, WorkbenchPlayer, WorkbenchTable } from '@/api/types'
import AiPlayerRecognition from '@/components/batches/AiPlayerRecognition.vue'
import PlayerSelect from '@/components/common/PlayerSelect.vue'
import MatchSettleDialog from '@/components/workbench/MatchSettleDialog.vue'
import SettleDialog from '@/components/workbench/SettleDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { formatCents, formatChange } from '@/utils/money'

const COLLAPSE_KEY = 'lol_settle_workbench_collapsed'
const SKIP_TEA_PREFIX = 'lol_settle_skip_tea_'
const ACTIVE_TABLE_PREFIX = 'lol_settle_active_table_'

const props = defineProps<{
  stakeCents: number
  teaCents: number
}>()

const emit = defineEmits<{
  (event: 'settled'): void
}>()

const auth = useAuthStore()
const skipTeaStorageKey = computed(
  () => `${SKIP_TEA_PREFIX}${auth.user?.username || 'default'}`,
)
const activeTableStorageKey = computed(
  () => `${ACTIVE_TABLE_PREFIX}${auth.user?.username || 'default'}`,
)
function readSkipTeaPref(): boolean {
  try {
    return localStorage.getItem(skipTeaStorageKey.value) === '1'
  } catch {
    return false
  }
}
function readActiveTablePref(): number | null {
  try {
    const raw = localStorage.getItem(activeTableStorageKey.value)
    if (!raw) return null
    const id = Number(raw)
    return Number.isInteger(id) && id > 0 ? id : null
  } catch {
    return null
  }
}

const loading = ref(false)
const savingTable = ref(false)
const skipTea = ref(readSkipTeaPref())
const tables = ref<WorkbenchTable[]>([])
const activeTableId = ref<number | null>(readActiveTablePref())
const winnerIds = ref<number[]>([])
const teaOnlyIds = ref<number[]>([])
const searchPickId = ref<number | null>(null)
const collapsed = ref(localStorage.getItem(COLLAPSE_KEY) === '1')

const settleOpen = ref(false)
const lobbyAiVisible = ref(false)
const matchDialogOpen = ref(false)

const activeTable = computed<WorkbenchTable | null>(() => {
  if (!tables.value.length) return null
  return tables.value.find((t) => t.id === activeTableId.value) || tables.value[0]
})

const activePlayers = computed<WorkbenchPlayer[]>(() => activeTable.value?.players || [])
const isFullRoom = computed(() => activePlayers.value.length === 10)
const teaOnlySet = computed(() => new Set(teaOnlyIds.value))
const settlePlayers = computed(() =>
  activePlayers.value.filter((p) => !teaOnlySet.value.has(p.id)),
)
const isEvenSettle = computed(
  () =>
    (skipTea.value || isFullRoom.value) &&
    settlePlayers.value.length >= 2 &&
    settlePlayers.value.length % 2 === 0,
)
const targetWinCount = computed(() =>
  isEvenSettle.value ? settlePlayers.value.length / 2 : 0,
)
const winnerSet = computed(() => new Set(winnerIds.value))
const isReadySettle = computed(
  () => isEvenSettle.value && winnerIds.value.length === targetWinCount.value,
)
const loserIds = computed(() =>
  settlePlayers.value.filter((p) => !winnerSet.value.has(p.id)).map((p) => p.id),
)
const scaleLabel = computed(() => {
  if (!isEvenSettle.value) return ''
  const n = targetWinCount.value
  const t = teaOnlyIds.value.length
  if (skipTea.value) {
    return `${n}V${n} · 不扣茶`
  }
  return t > 0 ? `${n}V${n} + ${t}发包` : `${n}V${n}`
})
const settleButtonLabel = computed(() => {
  if (skipTea.value) {
    return scaleLabel.value ? `纯清包（${scaleLabel.value}）` : '纯清包（不扣茶水）'
  }
  return scaleLabel.value ? `一键清包（${scaleLabel.value}）` : '一键清包'
})

watch(skipTea, (val) => {
  try {
    localStorage.setItem(skipTeaStorageKey.value, val ? '1' : '0')
  } catch {
    // ignore
  }
  reconcileWinners()
})

watch(activeTableId, (val) => {
  try {
    if (val && val > 0) {
      localStorage.setItem(activeTableStorageKey.value, String(val))
    } else {
      localStorage.removeItem(activeTableStorageKey.value)
    }
  } catch {
    // ignore
  }
})

function toggleCollapsed() {
  collapsed.value = !collapsed.value
  try {
    localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
  } catch {
    // ignore
  }
}

function selectTable(tableId: number) {
  if (activeTableId.value === tableId) return
  activeTableId.value = tableId
  clearMarks()
}

function clearMarks() {
  winnerIds.value = []
  teaOnlyIds.value = []
}

function reconcileWinners() {
  const valid = new Set(activePlayers.value.map((p) => p.id))
  teaOnlyIds.value = teaOnlyIds.value.filter((id) => valid.has(id))
  const tSet = new Set(teaOnlyIds.value)
  const settleCount = activePlayers.value.filter((p) => !tSet.has(p.id)).length
  const maxWinners = Math.floor(settleCount / 2)
  winnerIds.value = winnerIds.value
    .filter((id) => valid.has(id) && !tSet.has(id))
    .slice(0, maxWinners)
}

async function loadTables() {
  loading.value = true
  try {
    const list = await workbenchApi.tables()
    tables.value = list
    const preferred = activeTableId.value ?? readActiveTablePref()
    if (!preferred || !list.some((t) => t.id === preferred)) {
      activeTableId.value = list[0]?.id ?? null
      clearMarks()
    } else {
      activeTableId.value = preferred
      reconcileWinners()
    }
  } finally {
    loading.value = false
  }
}

function replaceTableRow(updated: WorkbenchTable) {
  const idx = tables.value.findIndex((t) => t.id === updated.id)
  if (idx >= 0) tables.value[idx] = updated
  else tables.value.push(updated)
  reconcileWinners()
}

async function createNewTable() {
  if (savingTable.value) return
  savingTable.value = true
  try {
    const created = await workbenchApi.createTable()
    tables.value.push(created)
    activeTableId.value = created.id
    clearMarks()
    ElMessage.success(`已新增「${created.name}」`)
  } finally {
    savingTable.value = false
  }
}

async function updateActivePlayers(nextIds: number[]): Promise<boolean> {
  if (!activeTable.value || savingTable.value) return false
  savingTable.value = true
  try {
    const updated = await workbenchApi.updateTable(activeTable.value.id, { player_ids: nextIds })
    replaceTableRow(updated)
    return true
  } finally {
    savingTable.value = false
  }
}

async function onSearchPick(opt: PlayerOption | null) {
  searchPickId.value = null
  if (!opt || !activeTable.value) return
  if (opt.is_blacklisted) {
    ElMessage.warning(`「${opt.game_id}」在黑名单中，不能入房`)
    return
  }
  if (activeTable.value.player_ids.includes(opt.id)) {
    ElMessage.info(`「${opt.game_id}」已在当前房间中`)
    return
  }
  if (activeTable.value.player_ids.length >= 10) {
    ElMessage.warning(`「${activeTable.value.name}」已满 10 人，请先移除或新建房间`)
    return
  }
  const ok = await updateActivePlayers([...activeTable.value.player_ids, opt.id])
  if (ok) ElMessage.success(`已将「${opt.game_id}」加入「${activeTable.value.name}」`)
}

async function addPlayerToActiveTable(row: PlayerRow) {
  if (collapsed.value) {
    collapsed.value = false
  }
  if (!activeTable.value) {
    await loadTables()
  }
  if (!activeTable.value) return
  if (row.is_blacklisted) {
    ElMessage.warning(`「${row.game_id}」在黑名单中，不能入房`)
    return
  }
  if (activeTable.value.player_ids.includes(row.id)) {
    ElMessage.info(`「${row.game_id}」已在「${activeTable.value.name}」中`)
    return
  }
  if (activeTable.value.player_ids.length >= 10) {
    ElMessage.warning(`「${activeTable.value.name}」已满 10 人，可新建房间或移出一位玩家`)
    return
  }
  const ok = await updateActivePlayers([...activeTable.value.player_ids, row.id])
  if (ok) ElMessage.success(`已将「${row.game_id}」加入「${activeTable.value.name}」`)
}

async function removePlayer(playerId: number) {
  if (!activeTable.value) return
  const nextIds = activeTable.value.player_ids.filter((id) => id !== playerId)
  await updateActivePlayers(nextIds)
}

async function onTableCommand(cmd: string) {
  const tbl = activeTable.value
  if (!tbl) return
  if (cmd === 'rename') {
    try {
      const { value } = await ElMessageBox.prompt('请输入新的房间名称', '重命名房间', {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        inputValue: tbl.name,
        inputValidator: (v) => (v && v.trim().length > 0 ? true : '房间名不能为空'),
      })
      savingTable.value = true
      try {
        const updated = await workbenchApi.updateTable(tbl.id, { name: value.trim() })
        replaceTableRow(updated)
      } finally {
        savingTable.value = false
      }
    } catch {
      // cancel
    }
  } else if (cmd === 'clear') {
    try {
      await ElMessageBox.confirm(
        `清空「${tbl.name}」内的 ${tbl.players.length} 名玩家？（仅清空本房成员，绝不影响玩家库资料与余额）`,
        '清空房间',
        { confirmButtonText: '确认清空', cancelButtonText: '取消', type: 'warning' },
      )
      clearMarks()
      await updateActivePlayers([])
    } catch {
      // cancel
    }
  } else if (cmd === 'delete') {
    if (tables.value.length <= 1) return
    try {
      await ElMessageBox.confirm(`删除房间「${tbl.name}」？（不影响玩家库资料）`, '删除房间', {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning',
      })
      savingTable.value = true
      try {
        await workbenchApi.deleteTable(tbl.id)
        tables.value = tables.value.filter((t) => t.id !== tbl.id)
        activeTableId.value = tables.value[0]?.id ?? null
        clearMarks()
        ElMessage.success(`已删除「${tbl.name}」`)
      } finally {
        savingTable.value = false
      }
    } catch {
      // cancel
    }
  }
}

function onLobbyAiDeposited() {
  void loadTables()
}

async function onApplyLobbyAi(
  ids: number[],
  meta?: { auto: boolean; hasPending: boolean },
) {
  if (!activeTable.value || !ids.length) return
  const unique = [...new Set(ids)].slice(0, 10)
  const existing = new Set(activeTable.value.player_ids)
  const fresh = unique.filter((id) => !existing.has(id))

  if (!fresh.length) {
    if (!meta?.auto) {
      lobbyAiVisible.value = false
    } else if (!meta.hasPending) {
      ElMessage.info('识别到的玩家已在当前房间中')
    }
    return
  }

  const emptySeats = 10 - activeTable.value.player_ids.length
  if (fresh.length <= emptySeats) {
    const ok = await updateActivePlayers([...activeTable.value.player_ids, ...fresh])
    if (!ok) return
    if (meta?.auto) {
      ElMessage.success(
        meta.hasPending
          ? `已自动入房 ${fresh.length} 人，下方可对未建档/待确认玩家点「+ 新建并选用」或「一键新建全部未匹配」`
          : `已自动入房 ${fresh.length} 人`,
      )
    } else {
      ElMessage.success(`已将 ${fresh.length} 位玩家加入「${activeTable.value.name}」`)
      lobbyAiVisible.value = false
    }
    return
  }

  try {
    await ElMessageBox.confirm(
      `识别出 ${unique.length} 人，但当前房间只剩 ${emptySeats} 个空位，是否用识别结果覆盖当前房间成员？`,
      '覆盖当前房间',
      { confirmButtonText: '覆盖', cancelButtonText: '不覆盖', type: 'warning' },
    )
  } catch {
    return
  }

  const ok = await updateActivePlayers(unique)
  if (!ok) return
  ElMessage.success(`已覆盖并入房 ${unique.length} 位玩家`)
  if (!meta?.auto) {
    lobbyAiVisible.value = false
  }
}

function toggleTeaOnly(playerId: number) {
  if (teaOnlySet.value.has(playerId)) {
    teaOnlyIds.value = teaOnlyIds.value.filter((id) => id !== playerId)
  } else {
    teaOnlyIds.value = [...teaOnlyIds.value, playerId]
    winnerIds.value = winnerIds.value.filter((id) => id !== playerId)
  }
  reconcileWinners()
}

function toggleWinner(playerId: number) {
  if (teaOnlySet.value.has(playerId)) {
    ElMessage.info(
      skipTea.value
        ? '该玩家已标为「跳过」，点右上角「跳过」可切回清包'
        : '该玩家已标为「发包（只扣茶水）」，点右上角「发包」可切回记账',
    )
    return
  }
  if (winnerSet.value.has(playerId)) {
    winnerIds.value = winnerIds.value.filter((id) => id !== playerId)
    return
  }
  if (!skipTea.value && !isFullRoom.value) {
    ElMessage.info(`房间需凑满 10 人后再选择胜方（当前 ${activePlayers.value.length}/10 人）`)
    return
  }
  if (!isEvenSettle.value) {
    ElMessage.info(
      settlePlayers.value.length < 2
        ? '至少需要保留 2 名记账玩家（1V1）'
        : skipTea.value
          ? '纯清包参与记账人数需为偶数（2/4/6/8/10），请增减 1 人或标「包」跳过'
          : '发包人数需为偶数（0/2/4/6/8 人），请再标 1 人或取消 1 人发包后再选胜方',
    )
    return
  }
  if (winnerIds.value.length >= targetWinCount.value) {
    ElMessage.info(`本局胜方最多选 ${targetWinCount.value} 人，可先点已选的胜方取消后再改选`)
    return
  }
  winnerIds.value = [...winnerIds.value, playerId]
}

function seatClasses(playerId: number) {
  if (teaOnlySet.value.has(playerId)) return 'is-tea-only'
  if (winnerSet.value.has(playerId)) return 'is-win'
  if (isReadySettle.value) return 'is-loss'
  return ''
}

function previewNetText(player: WorkbenchPlayer): string {
  if (teaOnlySet.value.has(player.id)) {
    if (skipTea.value) return '不参与'
    return player.effective_tea_cents === 0
      ? '免茶 ¥0'
      : formatChange(-player.effective_tea_cents)
  }
  const isWin = winnerSet.value.has(player.id)
  const teaDeduction = skipTea.value ? 0 : player.effective_tea_cents
  const net = (isWin ? props.stakeCents : -props.stakeCents) - teaDeduction
  return formatChange(net)
}

function openGlobalMatchSettle() {
  matchDialogOpen.value = true
}

async function onTableSettled() {
  clearMarks()
  await loadTables()
  emit('settled')
}

async function onGlobalMatchSettled(_session: SessionRow, syncPlayerIds?: number[]) {
  const canSync =
    syncPlayerIds &&
    (skipTea.value
      ? syncPlayerIds.length >= 2 && syncPlayerIds.length <= 10
      : syncPlayerIds.length === 10)
  if (canSync && activeTable.value) {
    clearMarks()
    await updateActivePlayers(syncPlayerIds)
  } else {
    await loadTables()
  }
  emit('settled')
}

defineExpose({
  addPlayerToActiveTable,
  refreshTables: loadTables,
})

onMounted(() => {
  void loadTables()
})
</script>

<style scoped>
.sw-card {
  margin-bottom: 14px;
  padding: 12px 16px;
}

.sw-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.sw-head-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.sw-title {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
}

.sw-pill {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.sw-pill.warn {
  background: rgba(230, 162, 60, 0.16);
  border-color: rgba(230, 162, 60, 0.55);
  color: var(--el-color-warning-dark-2, #b88230);
}

.sw-skip-switch {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.sw-skip-banner {
  padding: 8px 12px;
  border-radius: var(--app-radius-md);
  background: rgba(230, 162, 60, 0.14);
  border: 1px solid rgba(230, 162, 60, 0.48);
  color: var(--el-color-warning-dark-2, #b88230);
  font-size: 12.5px;
  line-height: 1.5;
}

.sw-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.sw-body {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.sw-tabs-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.sw-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.sw-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: var(--app-radius-sm, 8px);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  color: var(--app-text-main);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.12s ease;
}

.sw-tab:hover {
  border-color: var(--app-primary);
}

.sw-tab.is-active {
  background: var(--app-primary);
  border-color: var(--app-primary);
  color: #fff;
}

.sw-tab-add {
  border-style: dashed;
  color: var(--app-text-muted);
}

.sw-tab-count {
  font-size: 11px;
  opacity: 0.85;
  font-variant-numeric: tabular-nums;
}

.sw-tab.is-active .sw-tab-count.is-full {
  color: #fff;
}

.sw-tools {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.sw-search {
  flex: 1;
  min-width: 240px;
  max-width: 420px;
}

.sw-tool-btns {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.sw-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}

.sw-seat {
  position: relative;
  padding: 9px 10px;
  border-radius: var(--app-radius-md);
  border: 1.5px solid var(--app-border);
  background: var(--app-bg-subtle);
  cursor: pointer;
  user-select: none;
  display: flex;
  flex-direction: column;
  gap: 5px;
  transition: border-color 0.12s ease, background-color 0.12s ease, transform 0.12s ease;
}

.sw-seat:hover {
  border-color: var(--app-primary);
}

.sw-seat.is-win {
  border-color: var(--el-color-success);
  background: rgba(103, 194, 58, 0.12);
}

.sw-seat.is-loss {
  border-color: rgba(245, 108, 108, 0.65);
  background: rgba(245, 108, 108, 0.08);
}

.sw-seat.is-tea-only {
  border-style: dashed;
  border-color: rgba(230, 162, 60, 0.78);
  background: rgba(230, 162, 60, 0.09);
}

.sw-seat-actions {
  position: absolute;
  top: 4px;
  right: 5px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
}

.sw-seat-pkg {
  height: 18px;
  padding: 0 5px;
  border: 1px solid var(--app-border);
  border-radius: 4px;
  background: var(--app-bg-panel);
  color: var(--app-text-muted);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 16px;
  cursor: pointer;
}

.sw-seat-pkg:hover {
  border-color: var(--el-color-warning);
  color: var(--el-color-warning-dark-2, #b88230);
}

.sw-seat-pkg.is-active {
  border-color: var(--el-color-warning);
  background: var(--el-color-warning);
  color: #fff;
}

.sw-seat-remove {
  width: 18px;
  height: 18px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--app-text-muted);
  font-size: 14px;
  line-height: 18px;
  text-align: center;
  cursor: pointer;
  padding: 0;
}

.sw-seat-remove:hover {
  background: rgba(245, 108, 108, 0.16);
  color: var(--el-color-danger);
}

.sw-seat-top {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-right: 52px;
  min-width: 0;
}

.sw-seat-name {
  font-weight: 650;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sw-side-tag {
  flex: none;
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
}

.sw-side-tag.win {
  background: var(--el-color-success);
  color: #fff;
}

.sw-side-tag.loss {
  background: var(--el-color-danger);
  color: #fff;
}

.sw-side-tag.tea {
  background: var(--el-color-warning);
  color: #fff;
}

.sw-seat-tags {
  min-height: 20px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

.sw-seat-rank {
  max-width: 100%;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  font-size: 11px;
  color: var(--app-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sw-tea-muted {
  font-size: 11px;
  color: var(--app-text-muted);
}

.sw-seat-bottom {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
  font-variant-numeric: tabular-nums;
}

.sw-balance {
  font-size: 12.5px;
  font-weight: 600;
}

.sw-balance.is-neg {
  color: var(--el-color-danger);
}

.sw-net-preview {
  font-size: 12px;
  font-weight: 700;
}

.sw-net-preview.win {
  color: var(--el-color-success);
}

.sw-net-preview.loss {
  color: var(--el-color-danger);
}

.sw-net-preview.tea {
  color: var(--el-color-warning-dark-2, #b88230);
}

.sw-empty {
  padding: 18px 12px;
  text-align: center;
  font-size: 13px;
  color: var(--app-text-muted);
  border: 1px dashed var(--app-border);
  border-radius: var(--app-radius-md);
}

.sw-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 6px;
  border-top: 1px solid var(--app-border);
}

.sw-footer-info {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 13px;
}

.sw-footer-info .sep {
  color: var(--app-border-strong);
}

.win-ok {
  color: var(--el-color-success);
  font-weight: 650;
}

.sw-footer-btns {
  display: flex;
  align-items: center;
  gap: 8px;
}

@media (max-width: 1100px) {
  .sw-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
