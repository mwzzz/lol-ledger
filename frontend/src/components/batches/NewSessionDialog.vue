<template>
  <el-dialog
    :model-value="modelValue"
    title="新增场次"
    width="min(720px, 94vw)"
    top="6vh"
    :close-on-click-modal="false"
    @update:model-value="close"
  >
    <AiPlayerRecognition
      ref="aiRef"
      :active="modelValue"
      :tea-free-keys="teaFreeKeys"
      :tea-fee-cents="teaCents"
      @apply="applyAiPlayers"
      @deposited="onPlayerDeposited"
    />

    <div class="tea-bar">
      <span class="tea-bar-label">本局茶水</span>
      <el-input
        v-model="teaInput"
        size="small"
        class="tea-bar-input"
        placeholder="0"
        autocomplete="off"
      >
        <template #prefix>¥</template>
      </el-input>
      <div class="tea-chips">
        <button
          v-for="preset in TEA_PRESETS"
          :key="preset"
          type="button"
          class="tea-chip"
          :class="{ 'is-active': parsedTeaCents === preset }"
          @click="selectTeaPreset(preset)"
        >
          ¥{{ formatYuanShort(preset) }}
        </button>
      </div>
      <span v-if="!teaValid" class="danger small">请输入 ≥0 的金额（最多两位小数）</span>
      <span v-else class="muted small">仅本局生效，免茶水与专属茶水仍优先</span>
    </div>

    <div class="players-head">
      <span class="section-title">参与玩家</span>
      <span class="count" :class="{ full: filledCount === 10 }">{{ filledCount }}/10</span>
      <div class="spacer"></div>
      <span class="muted small">同一局不能重复选同一个人</span>
    </div>

    <div class="slots">
      <div v-for="(slot, index) in slots" :key="index" class="slot" :class="{ empty: !slot }">
        <span class="idx">#{{ index + 1 }}</span>
        <PlayerSelect
          :ref="(el) => setSlotSelectRef(index, el)"
          v-model="slots[index]"
          :exclude-ids="otherSelected(index)"
          :tea-free-keys="teaFreeKeys"
          :placeholder="slot ? '已选择' : '+ 添加'"
        />
        <el-button
          v-if="slot"
          link
          :type="isSlotLowOrNeg(slot) ? 'warning' : 'primary'"
          size="small"
          class="slot-deposit"
          :class="{ 'is-alert': isSlotLowOrNeg(slot) }"
          :loading="depositLoadingId === slot"
          @click="openSlotDeposit(slot)"
        >
          + 加押
        </el-button>
        <el-button v-if="slot" link type="info" class="clear" @click="slots[index] = null">
          清空
        </el-button>
      </div>
    </div>

    <div class="add-row">
      <PlayerSelect
        v-model="adding"
        :exclude-ids="selectedIds"
        :tea-free-keys="teaFreeKeys"
        placeholder="搜索并添加玩家"
      />
    </div>

    <div class="summary">
      <span>已选 <b>{{ filledCount }}</b> 人</span>
      <span>单人茶水 <b>¥{{ formatCents(teaCents) }}</b></span>
      <span>茶水合计 <b>¥{{ formatCents(teaTotalCents) }}</b></span>
      <span v-if="previewState === 'idle'" class="muted">选择玩家后自动校验押金</span>
      <span v-else-if="previewState === 'loading'" class="muted">正在校验押金…</span>
      <template v-else-if="previewState === 'error'">
        <span class="danger">押金校验失败，校验通过前不能创建</span>
        <el-button link type="primary" size="small" @click="retryPreview">重试</el-button>
      </template>
      <span v-else-if="previewState === 'negative'" class="danger">
        有 {{ preview?.negative_count }} 人会扣成负数：{{ preview?.negative_players?.join('、') }}
      </span>
      <span v-else class="muted">没有人的押金会被扣成负数</span>
      <span v-if="bonusDeductTotal > 0" class="muted">
        其中赠金抵扣 ¥{{ formatCents(bonusDeductTotal) }}
      </span>
      <span v-if="customTeaItems.length" class="warn">
        含专属茶水：{{ customTeaItems.map((i) => `${i.game_id} ¥${formatCents(i.deduct_cents)}`).join('、') }}
      </span>
      <span v-if="lowDepositPlayers.length" class="warn">
        押金不足（&lt;11局）：{{ lowDepositPlayers.join('、') }}
      </span>
    </div>

    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!canCreate" @click="submit">
        创建
      </el-button>
    </template>

    <DepositDialog
      v-model="depositVisible"
      :player="depositTarget"
      mode="add"
      @saved="onSlotDepositSaved"
    />
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref, watch } from 'vue'

import { playerApi, sessionApi, settingsApi, toolListApi } from '@/api'
import type { PlayerRow, PreviewPayload } from '@/api/types'
import AiPlayerRecognition from '@/components/batches/AiPlayerRecognition.vue'
import PlayerSelect from '@/components/common/PlayerSelect.vue'
import DepositDialog from '@/components/players/DepositDialog.vue'
import { useAppStore } from '@/stores/app'
import { compressLobbyImage } from '@/utils/imageCompress'
import { formatCents, formatYuanShort, parseYuan } from '@/utils/money'
import { nameKey } from '@/utils/names'

const app = useAppStore()

const props = defineProps<{ modelValue: boolean }>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'created', value: Record<string, never>): void
}>()

type PreviewState = 'idle' | 'loading' | 'error' | 'safe' | 'negative'

const aiRef = ref<{
  syncPlayer: (player: PlayerRow) => void
  getSourceFile: () => File | null
} | null>(null)
const slotSelectRefs = ref<(({ updatePlayerOption: (player: PlayerRow) => void } | null))[]>([])
const depositVisible = ref(false)
const depositTarget = ref<PlayerRow | null>(null)
const depositLoadingId = ref<number | null>(null)

function setSlotSelectRef(index: number, el: unknown) {
  slotSelectRefs.value[index] =
    (el as { updatePlayerOption: (player: PlayerRow) => void } | null) || null
}

const slots = ref<(number | null)[]>(Array(10).fill(null))
const adding = ref<number | null>(null)
const saving = ref(false)
const preview = ref<PreviewPayload | null>(null)
const previewLoading = ref(false)
const previewError = ref(false)
const teaFreeKeys = ref<string[]>([])
const TEA_PRESETS = [200, 300, 500]
const defaultTeaCents = ref(200)
const teaInput = ref('2')
const parsedTeaCents = computed(() => parseYuan(teaInput.value))
const teaValid = computed(() => parsedTeaCents.value !== null && parsedTeaCents.value >= 0)
const teaCents = computed(() =>
  parsedTeaCents.value !== null && parsedTeaCents.value >= 0
    ? parsedTeaCents.value
    : defaultTeaCents.value,
)

function selectTeaPreset(cents: number) {
  teaInput.value = formatYuanShort(cents)
}

const filledIds = computed(() => slots.value.filter((item): item is number => Boolean(item)))
const filledCount = computed(() => filledIds.value.length)
const selectedIds = computed(() => filledIds.value)

const teaTotalCents = computed(() =>
  preview.value ? preview.value.tea_total_cents : teaCents.value * filledCount.value,
)

const customTeaItems = computed(() =>
  (preview.value?.items || []).filter((item) => item.custom_tea),
)

const bonusDeductTotal = computed(
  () => preview.value?.items.reduce((sum, item) => sum + item.bonus_deduct_cents, 0) || 0,
)

const lowDepositPlayers = computed(() => {
  if (!preview.value) return []
  return preview.value.items
    .filter((item) => item.deduct_cents > 0 && item.before_cents < item.deduct_cents * 11)
    .map((item) => item.game_id)
})

const negativeIdSet = computed(() => {
  const set = new Set<number>()
  for (const item of preview.value?.items || []) {
    if (item.negative) set.add(item.player_id)
  }
  return set
})

const lowDepositIdSet = computed(() => {
  const set = new Set<number>()
  for (const item of preview.value?.items || []) {
    if (item.deduct_cents > 0 && item.before_cents < item.deduct_cents * 11) {
      set.add(item.player_id)
    }
  }
  return set
})

function isSlotLowOrNeg(playerId: number): boolean {
  return negativeIdSet.value.has(playerId) || lowDepositIdSet.value.has(playerId)
}

const previewState = computed<PreviewState>(() => {
  if (!filledCount.value) return 'idle'
  if (previewLoading.value) return 'loading'
  if (previewError.value || !preview.value) return 'error'
  return preview.value.negative_count > 0 ? 'negative' : 'safe'
})

const previewReady = computed(
  () => previewState.value === 'safe' || previewState.value === 'negative',
)
const canCreate = computed(
  () => filledCount.value > 0 && teaValid.value && previewReady.value && !saving.value,
)

async function loadTeaFreePlayers() {
  try {
    const data = await toolListApi.list()
    const list = data.lists.find((item) => item.name === '免茶水')
    teaFreeKeys.value = (list?.items || []).map((item) => nameKey(item.content)).filter(Boolean)
  } catch {
    teaFreeKeys.value = []
  }
}

async function loadTeaCents() {
  try {
    const settings = await settingsApi.get()
    const cents = Number.isFinite(settings.last_tea_cents) ? settings.last_tea_cents : 200
    defaultTeaCents.value = cents
    teaInput.value = formatYuanShort(cents)
  } catch {
    defaultTeaCents.value = 200
    teaInput.value = '2'
  }
}

function otherSelected(index: number): number[] {
  return slots.value.filter((item, position) => Boolean(item) && position !== index) as number[]
}

async function applyAiPlayers(
  ids: number[],
  meta?: { auto: boolean; hasPending: boolean },
) {
  const unique = [...new Set(ids)].slice(0, 10)
  if (!unique.length) return

  const existing = new Set(filledIds.value)
  const fresh = unique.filter((id) => !existing.has(id))
  if (!fresh.length) {
    if (!meta?.auto) ElMessage.info('识别到的人已经在场次里了')
    return
  }

  const emptySlots = slots.value
    .map((value, index) => (value === null ? index : -1))
    .filter((index) => index >= 0)

  if (fresh.length <= emptySlots.length) {
    fresh.forEach((id, position) => {
      slots.value[emptySlots[position]] = id
    })
    ElMessage.success(
      meta?.auto && meta?.hasPending
        ? `已自动填入 ${fresh.length} 人，另有未匹配/待确认项`
        : `已填入 ${fresh.length} 个玩家`,
    )
    return
  }

  try {
    await ElMessageBox.confirm(
      `识别出 ${unique.length} 人，但当前只剩 ${emptySlots.length} 个空位，是否用识别结果覆盖已选玩家？`,
      '覆盖当前选择',
      { confirmButtonText: '覆盖', cancelButtonText: '不覆盖', type: 'warning' },
    )
  } catch {
    return
  }
  slots.value = Array(10).fill(null)
  unique.forEach((id, position) => {
    slots.value[position] = id
  })
  ElMessage.success(`已填入 ${unique.length} 个玩家`)
}

watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) return
    resetPreviewState()
    slots.value = Array(10).fill(null)
    adding.value = null
    void loadTeaFreePlayers()
    void loadTeaCents()
  },
)

watch(adding, (value) => {
  if (!value) return
  const index = slots.value.findIndex((item) => !item)
  if (index >= 0) {
    slots.value[index] = value
  } else {
    ElMessage.warning('已经选满 10 人')
  }
  adding.value = null
})

let previewTimer: number | undefined
let previewSeq = 0

function resetPreviewState() {
  previewSeq += 1
  window.clearTimeout(previewTimer)
  preview.value = null
  previewLoading.value = false
  previewError.value = false
}

async function runPreview(seq: number) {
  try {
    const payload = await sessionApi.preview(filledIds.value, teaCents.value)
    if (seq !== previewSeq) return
    preview.value = payload
  } catch {
    if (seq !== previewSeq) return
    preview.value = null
    previewError.value = true
  } finally {
    if (seq === previewSeq) previewLoading.value = false
  }
}

function schedulePreview(immediate = false) {
  window.clearTimeout(previewTimer)
  previewSeq += 1
  const seq = previewSeq
  preview.value = null
  previewError.value = false
  if (!filledCount.value || !teaValid.value) {
    previewLoading.value = false
    return
  }
  previewLoading.value = true
  if (immediate) {
    void runPreview(seq)
  } else {
    previewTimer = window.setTimeout(() => void runPreview(seq), 300)
  }
}

function retryPreview() {
  schedulePreview(true)
}

function onPlayerDeposited(updated: PlayerRow) {
  aiRef.value?.syncPlayer(updated)
  for (const refItem of slotSelectRefs.value) {
    refItem?.updatePlayerOption(updated)
  }
  if (filledCount.value) {
    schedulePreview(true)
  }
}

async function openSlotDeposit(playerId: number) {
  if (depositLoadingId.value !== null) return
  depositLoadingId.value = playerId
  try {
    depositTarget.value = await playerApi.get(playerId)
    depositVisible.value = true
  } catch {
    ElMessage.error('获取玩家信息失败，请重试')
  } finally {
    depositLoadingId.value = null
  }
}

function onSlotDepositSaved(updated: PlayerRow) {
  onPlayerDeposited(updated)
  app.notifyPlayerCreated()
  void app.refreshToday()
  void app.refreshMyShift()
}

watch([() => filledIds.value.join(','), parsedTeaCents], () => schedulePreview())

function close() {
  resetPreviewState()
  emit('update:modelValue', false)
}

async function submit() {
  if (!filledCount.value) {
    ElMessage.warning('请至少选择 1 个玩家')
    return
  }
  if (!teaValid.value) {
    ElMessage.warning('请输入有效的茶水金额（≥0，最多两位小数）')
    return
  }
  if (!previewReady.value) {
    ElMessage.warning(
      previewState.value === 'loading' ? '正在校验押金，请稍候' : '押金校验失败，请先重试',
    )
    return
  }
  if (preview.value && preview.value.negative_count > 0) {
    try {
      await ElMessageBox.confirm(
        `有 ${preview.value.negative_count} 人会扣成负数：${preview.value.negative_players.join('、')}。仍要创建吗？`,
        '押金会变成负数',
        { confirmButtonText: '仍然创建', cancelButtonText: '再想想', type: 'warning' },
      )
    } catch {
      return
    }
  }

  saving.value = true
  const lobbyFile = aiRef.value?.getSourceFile() || null
  try {
    const created = await sessionApi.create({
      tea_fee_cents: teaCents.value,
      player_ids: filledIds.value,
    })
    if (lobbyFile) {
      try {
        const compressed = await compressLobbyImage(lobbyFile)
        await sessionApi.uploadMatchImage(created.id, compressed)
      } catch {
        ElMessage.warning('场次已创建，但开局图留存失败')
      }
    }
    if (created.tea_free_removed?.length) {
      ElMessage.info(`已自动去掉免茶水玩家：${created.tea_free_removed.join('、')}`)
    }
    ElMessage.success(`已开局：${created.name}`)
    emit('created', {})
    close()
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.tea-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
  margin-bottom: 12px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.tea-bar-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-main);
}

.tea-bar-input {
  width: 96px;
}

.tea-chips {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.tea-chip {
  height: 24px;
  padding: 0 9px;
  border-radius: 999px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-panel);
  color: var(--app-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  transition: all 0.14s ease;
}

.tea-chip:hover {
  border-color: var(--app-primary);
  color: var(--app-primary);
}

.tea-chip.is-active {
  background: var(--app-primary-soft);
  border-color: var(--app-primary);
  color: var(--app-primary);
  font-weight: 600;
}

.players-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}

.players-head .section-title {
  margin: 0;
}

.count {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.count.full {
  color: var(--el-color-warning);
}

.slots {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 14px;
  margin-bottom: 10px;
}

.slot {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 8px 4px 4px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.slot.empty {
  border-style: dashed;
}

.idx {
  width: 30px;
  text-align: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  font-variant-numeric: tabular-nums;
}

.slot-deposit {
  flex: none;
  font-size: 11.5px;
  padding: 0 2px;
  margin-left: 0;
  opacity: 0.78;
}

.slot-deposit:hover,
.slot-deposit.is-alert {
  opacity: 1;
  font-weight: 600;
}

.clear {
  flex: none;
  font-size: 12px;
  margin-left: 0;
}

.add-row {
  margin-bottom: 12px;
}

.summary {
  display: flex;
  flex-wrap: wrap;
  gap: 14px 18px;
  padding: 10px 12px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  border-radius: 8px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary);
}

.summary b {
  color: var(--el-text-color-primary);
  font-variant-numeric: tabular-nums;
}

.danger {
  color: var(--el-color-danger);
}

.warn {
  color: var(--el-color-warning);
}

.small {
  font-size: 11.5px;
}

@media (max-width: 640px) {
  .slots {
    grid-template-columns: 1fr;
  }
}
</style>
