<template>
  <el-dialog
    :model-value="modelValue"
    :title="skipTea ? '战绩图一键清包（纯清包 · 不扣茶水）' : '战绩图一键清包'"
    width="940px"
    :close-on-click-modal="false"
    class="match-settle-dialog"
    @update:model-value="(val: boolean) => emit('update:modelValue', val)"
  >
    <div class="msd-body">
      <el-alert
        v-if="skipTea"
        title="当前为「仅清包（不扣茶水）」模式：全员不扣任何茶水、不增加局数，发包玩家可直接点 × 移出，剩余胜负人数相等（1V1 ~ 5V5）即可清包；请确认已通过【开一局】扣过茶水！"
        type="warning"
        show-icon
        :closable="false"
      />
      <input
        ref="fileInput"
        type="file"
        accept="image/jpeg,image/png,image/webp,image/gif"
        hidden
        @change="onInput"
      />

      <div
        class="msd-dropzone"
        :class="{ 'is-dragging': dragging, 'has-result': !!result }"
        @click="pick"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
      >
        <div v-if="recognizing" class="msd-drop-inner">
          <el-icon class="is-loading"><Loading /></el-icon>
          <span>正在识别战绩图（胜方 / 败方 10 人）...</span>
        </div>
        <div v-else-if="previewUrl" class="msd-preview-bar">
          <img :src="previewUrl" alt="战绩截图" class="msd-thumb" />
          <div class="msd-preview-meta">
            <div>
              <b>{{ fileName || '剪贴板截图' }}</b>
              <span v-if="result" class="muted"> · {{ result.elapsed_ms }}ms</span>
            </div>
            <div class="muted small">点击、拖拽新截图，或直接 Ctrl+V 粘贴即可重新识别</div>
          </div>
          <el-button size="small" @click.stop="pick">换图</el-button>
        </div>
        <div v-else class="msd-drop-inner">
          <el-icon><MagicStick /></el-icon>
          <div>
            <div><b>点击上传、拖拽或直接 Ctrl+V 粘贴</b> WeGame / 英雄联盟战绩结算截图</div>
            <div class="muted small">
              {{
                skipTea
                  ? '自动区分「胜方」与「败方」；纯清包模式下可直接点 × 移出发包玩家，剩余胜负人数相等（1V1 ~ 5V5）即可'
                  : '自动区分「胜方」与「败方」；发包玩家点「发包」标为只扣茶水，本局需满 10 人且胜负人数相等'
              }}
            </div>
          </div>
        </div>
      </div>

      <el-alert v-if="errorText" :title="errorText" type="error" show-icon :closable="false" />

      <div v-if="warnings.length" class="msd-warnings">
        <el-alert
          v-for="(w, idx) in warnings"
          :key="idx"
          :title="w"
          type="warning"
          show-icon
          :closable="false"
        />
      </div>

      <template v-if="result">
        <div class="msd-toolbar">
          <div class="msd-counts">
            <span class="cnt win">胜方：{{ resolvedWinnerIds.length }}</span>
            <span class="cnt loss">败方：{{ resolvedLoserIds.length }}</span>
            <span v-if="!skipTea && teaOnly.length > 0" class="cnt tea">
              发包（只扣茶水）：{{ resolvedTeaOnlyIds.length }}
            </span>
            <span v-if="!skipTea && totalResolvedCount !== 10" class="cnt err">
              需满 10 人（当前 {{ totalResolvedCount }}/10）
            </span>
            <span
              v-else-if="resolvedWinnerIds.length !== resolvedLoserIds.length"
              class="cnt err"
            >
              胜负人数需相等（当前 {{ resolvedWinnerIds.length }} vs {{ resolvedLoserIds.length }}）
            </span>
            <span v-if="duplicateIds.size > 0" class="cnt err">存在 {{ duplicateIds.size }} 个重复玩家</span>
            <span v-if="blacklistedNames.length > 0" class="cnt err">
              含黑名单：{{ blacklistedNames.join('、') }}
            </span>
          </div>
          <el-button size="small" @click="swapSides">胜负互换</el-button>
        </div>

        <div class="msd-columns">
          <div class="msd-col msd-col-win">
            <div class="msd-col-head">
              <b>胜方（+本金）</b>
              <span class="muted small">{{ winners.length }} 项 / 已匹配 {{ resolvedWinnerIds.length }}</span>
            </div>
            <div class="msd-items">
              <div
                v-for="(slot, idx) in winners"
                :key="slot.key"
                class="msd-slot"
                :class="{
                  'is-unmatched': !slot.playerId,
                  'is-dup': slot.playerId !== null && duplicateIds.has(slot.playerId),
                  'is-black': Boolean(slot.selectedPlayer?.is_blacklisted),
                }"
              >
                <div class="msd-slot-top">
                  <span class="msd-raw" :title="slot.rawName">{{ slot.rawName || '手动添加' }}</span>
                  <div class="msd-slot-ops">
                    <el-button
                      v-if="!slot.playerId && slot.rawName"
                      link
                      type="primary"
                      size="small"
                      :loading="creatingKey === slot.key"
                      @click="quickCreate(slot)"
                    >
                      一键建档
                    </el-button>
                    <el-button
                      v-if="!skipTea"
                      link
                      type="warning"
                      size="small"
                      title="标为发包：只扣本局茶水、加局数，不加减清包本金"
                      @click="moveToTeaOnly('win', idx)"
                    >
                      发包
                    </el-button>
                    <el-button link size="small" @click="moveSlot('win', 'loss', idx)">→ 败方</el-button>
                    <el-button
                      v-if="skipTea || totalSlotCount > 10"
                      link
                      type="danger"
                      size="small"
                      :title="skipTea ? '移出发包或不参与清包的玩家' : '删除 AI 多余误识别项'"
                      @click="removeSlot('win', idx)"
                    >
                      ×
                    </el-button>
                  </div>
                </div>
                <el-select
                  v-if="slot.candidates.length > 0 && !slot.useManualSearch"
                  v-model="slot.playerId"
                  size="small"
                  clearable
                  placeholder="请选择匹配玩家"
                  style="width: 100%"
                  @change="(id: number | undefined) => onPickCandidate(slot, id ?? null)"
                >
                  <el-option
                    v-for="c in slot.candidates"
                    :key="c.player.id"
                    :value="c.player.id"
                    :label="candidateLabel(c)"
                  />
                </el-select>
                <PlayerSelect
                  v-else
                  :model-value="slot.playerId"
                  :exclude-ids="allUsedIdsExcept(slot.playerId)"
                  placeholder="搜索并选择玩家"
                  @change="(opt) => onPickManual(slot, opt)"
                />
                <div v-if="slot.candidates.length > 0" class="msd-switch-search">
                  <el-button link size="small" @click="slot.useManualSearch = !slot.useManualSearch">
                    {{ slot.useManualSearch ? '切回候选列表' : '搜玩家库改选' }}
                  </el-button>
                </div>
              </div>
              <div v-if="winners.length < 5 && totalSlotCount < 10" class="msd-add-row">
                <PlayerSelect
                  :model-value="null"
                  :exclude-ids="allUsedIdsExcept(null)"
                  placeholder="+ 补录胜方玩家"
                  @change="(opt) => appendManualSlot('win', opt)"
                />
              </div>
            </div>
          </div>

          <div class="msd-col msd-col-loss">
            <div class="msd-col-head">
              <b>败方（−本金）</b>
              <span class="muted small">{{ losers.length }} 项 / 已匹配 {{ resolvedLoserIds.length }}</span>
            </div>
            <div class="msd-items">
              <div
                v-for="(slot, idx) in losers"
                :key="slot.key"
                class="msd-slot"
                :class="{
                  'is-unmatched': !slot.playerId,
                  'is-dup': slot.playerId !== null && duplicateIds.has(slot.playerId),
                  'is-black': Boolean(slot.selectedPlayer?.is_blacklisted),
                }"
              >
                <div class="msd-slot-top">
                  <span class="msd-raw" :title="slot.rawName">{{ slot.rawName || '手动添加' }}</span>
                  <div class="msd-slot-ops">
                    <el-button
                      v-if="!slot.playerId && slot.rawName"
                      link
                      type="primary"
                      size="small"
                      :loading="creatingKey === slot.key"
                      @click="quickCreate(slot)"
                    >
                      一键建档
                    </el-button>
                    <el-button
                      v-if="!skipTea"
                      link
                      type="warning"
                      size="small"
                      title="标为发包：只扣本局茶水、加局数，不加减清包本金"
                      @click="moveToTeaOnly('loss', idx)"
                    >
                      发包
                    </el-button>
                    <el-button link size="small" @click="moveSlot('loss', 'win', idx)">← 胜方</el-button>
                    <el-button
                      v-if="skipTea || totalSlotCount > 10"
                      link
                      type="danger"
                      size="small"
                      :title="skipTea ? '移出发包或不参与清包的玩家' : '删除 AI 多余误识别项'"
                      @click="removeSlot('loss', idx)"
                    >
                      ×
                    </el-button>
                  </div>
                </div>
                <el-select
                  v-if="slot.candidates.length > 0 && !slot.useManualSearch"
                  v-model="slot.playerId"
                  size="small"
                  clearable
                  placeholder="请选择匹配玩家"
                  style="width: 100%"
                  @change="(id: number | undefined) => onPickCandidate(slot, id ?? null)"
                >
                  <el-option
                    v-for="c in slot.candidates"
                    :key="c.player.id"
                    :value="c.player.id"
                    :label="candidateLabel(c)"
                  />
                </el-select>
                <PlayerSelect
                  v-else
                  :model-value="slot.playerId"
                  :exclude-ids="allUsedIdsExcept(slot.playerId)"
                  placeholder="搜索并选择玩家"
                  @change="(opt) => onPickManual(slot, opt)"
                />
                <div v-if="slot.candidates.length > 0" class="msd-switch-search">
                  <el-button link size="small" @click="slot.useManualSearch = !slot.useManualSearch">
                    {{ slot.useManualSearch ? '切回候选列表' : '搜玩家库改选' }}
                  </el-button>
                </div>
              </div>
              <div v-if="losers.length < 5 && totalSlotCount < 10" class="msd-add-row">
                <PlayerSelect
                  :model-value="null"
                  :exclude-ids="allUsedIdsExcept(null)"
                  placeholder="+ 补录败方玩家"
                  @change="(opt) => appendManualSlot('loss', opt)"
                />
              </div>
            </div>
          </div>
        </div>

        <div v-if="!skipTea" class="msd-col msd-col-tea">
          <div class="msd-col-head">
            <div>
              <b>发包·只扣茶水（{{ resolvedTeaOnlyIds.length }} 人 · 可选）</b>
              <span class="muted small"> · 不加减清包本金，仅同步扣本局茶水并计入局数与签到</span>
            </div>
            <span class="muted small">{{ teaOnly.length }} 项</span>
          </div>
          <div v-if="teaOnly.length > 0" class="msd-tea-grid">
            <div
              v-for="(slot, idx) in teaOnly"
              :key="slot.key"
              class="msd-slot"
              :class="{
                'is-unmatched': !slot.playerId,
                'is-dup': slot.playerId !== null && duplicateIds.has(slot.playerId),
                'is-black': Boolean(slot.selectedPlayer?.is_blacklisted),
              }"
            >
              <div class="msd-slot-top">
                <span class="msd-raw" :title="slot.rawName">{{ slot.rawName || '手动添加' }}</span>
                <div class="msd-slot-ops">
                  <el-button
                    v-if="!slot.playerId && slot.rawName"
                    link
                    type="primary"
                    size="small"
                    :loading="creatingKey === slot.key"
                    @click="quickCreate(slot)"
                  >
                    一键建档
                  </el-button>
                  <el-button
                    link
                    size="small"
                    :disabled="winners.length >= 5"
                    @click="moveSlot('tea', 'win', idx)"
                  >
                    → 胜方
                  </el-button>
                  <el-button
                    link
                    size="small"
                    :disabled="losers.length >= 5"
                    @click="moveSlot('tea', 'loss', idx)"
                  >
                    → 败方
                  </el-button>
                  <el-button
                    v-if="totalSlotCount > 10"
                    link
                    type="danger"
                    size="small"
                    title="删除 AI 多余误识别项"
                    @click="removeSlot('tea', idx)"
                  >
                    ×
                  </el-button>
                </div>
              </div>
              <el-select
                v-if="slot.candidates.length > 0 && !slot.useManualSearch"
                v-model="slot.playerId"
                size="small"
                clearable
                placeholder="请选择匹配玩家"
                style="width: 100%"
                @change="(id: number | undefined) => onPickCandidate(slot, id ?? null)"
              >
                <el-option
                  v-for="c in slot.candidates"
                  :key="c.player.id"
                  :value="c.player.id"
                  :label="candidateLabel(c)"
                />
              </el-select>
              <PlayerSelect
                v-else
                :model-value="slot.playerId"
                :exclude-ids="allUsedIdsExcept(slot.playerId)"
                placeholder="搜索并选择玩家"
                @change="(opt) => onPickManual(slot, opt)"
              />
              <div v-if="slot.candidates.length > 0" class="msd-switch-search">
                <el-button link size="small" @click="slot.useManualSearch = !slot.useManualSearch">
                  {{ slot.useManualSearch ? '切回候选列表' : '搜玩家库改选' }}
                </el-button>
              </div>
            </div>
          </div>
          <div v-if="totalSlotCount < 10" class="msd-add-row">
            <PlayerSelect
              :model-value="null"
              :exclude-ids="allUsedIdsExcept(null)"
              placeholder="+ 添加发包玩家（只扣茶水，不参与清包）"
              @change="(opt) => appendManualSlot('tea', opt)"
            />
          </div>
        </div>
      </template>
    </div>

    <template #footer>
      <el-button @click="emit('update:modelValue', false)">关闭</el-button>
      <el-button
        :type="skipTea ? 'warning' : 'primary'"
        :disabled="!canProceedSettle"
        @click="settleConfirmOpen = true"
      >
        {{ settleButtonText }}
      </el-button>
    </template>

    <SettleDialog
      v-model="settleConfirmOpen"
      :winner-ids="resolvedWinnerIds"
      :loser-ids="resolvedLoserIds"
      :tea-only-ids="skipTea ? [] : resolvedTeaOnlyIds"
      :skip-tea="skipTea"
      :syncable-player-ids="allResolvedIds"
      :default-sync-to-table="Boolean(activeTableName)"
      :active-table-name="activeTableName"
      :match-image-file="sourceFile"
      @settled="onSettleDone"
    />
  </el-dialog>
</template>

<script setup lang="ts">
import { Loading, MagicStick } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onUnmounted, ref, watch } from 'vue'

import { aiApi, playerApi } from '@/api'
import type {
  AiCandidate,
  AiMatchRecognizePayload,
  AiPlayerItem,
  AiPlayerRef,
  PlayerOption,
  SessionRow,
} from '@/api/types'
import PlayerSelect from '@/components/common/PlayerSelect.vue'
import SettleDialog from '@/components/workbench/SettleDialog.vue'
import { useAppStore } from '@/stores/app'
import { formatBalance } from '@/utils/money'

interface MatchSlot {
  key: string
  rawName: string
  playerId: number | null
  selectedPlayer: AiPlayerRef | PlayerOption | null
  candidates: AiCandidate[]
  useManualSearch: boolean
}

const app = useAppStore()

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    activeTableName?: string
    skipTea?: boolean
  }>(),
  {
    activeTableName: '',
    skipTea: false,
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'settled', session: SessionRow, syncPlayerIds?: number[]): void
}>()

const MAX_BYTES = 5 * 1024 * 1024
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']

const fileInput = ref<HTMLInputElement>()
const recognizing = ref(false)
const dragging = ref(false)
const previewUrl = ref('')
const fileName = ref('')
const sourceFile = ref<File | null>(null)
const errorText = ref('')
const result = ref<AiMatchRecognizePayload | null>(null)
const winners = ref<MatchSlot[]>([])
const losers = ref<MatchSlot[]>([])
const teaOnly = ref<MatchSlot[]>([])
const creatingKey = ref<string | null>(null)
const settleConfirmOpen = ref(false)
let seq = 0
let controller: AbortController | null = null

const warnings = computed(() => result.value?.warnings || [])

const resolvedWinnerIds = computed(() =>
  winners.value.map((s) => s.playerId).filter((id): id is number => id !== null),
)
const resolvedLoserIds = computed(() =>
  losers.value.map((s) => s.playerId).filter((id): id is number => id !== null),
)
const resolvedTeaOnlyIds = computed(() =>
  props.skipTea
    ? []
    : teaOnly.value.map((s) => s.playerId).filter((id): id is number => id !== null),
)
const allResolvedIds = computed(() => [
  ...resolvedWinnerIds.value,
  ...resolvedLoserIds.value,
  ...resolvedTeaOnlyIds.value,
])
const totalSlotCount = computed(
  () => winners.value.length + losers.value.length + (props.skipTea ? 0 : teaOnly.value.length),
)
const totalResolvedCount = computed(() => allResolvedIds.value.length)

const duplicateIds = computed(() => {
  const counts = new Map<number, number>()
  for (const id of allResolvedIds.value) {
    counts.set(id, (counts.get(id) || 0) + 1)
  }
  return new Set([...counts.entries()].filter(([, n]) => n > 1).map(([id]) => id))
})

const blacklistedNames = computed(() =>
  [...winners.value, ...losers.value, ...(props.skipTea ? [] : teaOnly.value)]
    .filter((s) => s.selectedPlayer?.is_blacklisted)
    .map((s) => s.selectedPlayer?.game_id || s.rawName),
)

const canProceedSettle = computed(
  () =>
    (props.skipTea || totalResolvedCount.value === 10) &&
    resolvedWinnerIds.value.length >= 1 &&
    resolvedWinnerIds.value.length <= 5 &&
    resolvedWinnerIds.value.length === resolvedLoserIds.value.length &&
    duplicateIds.value.size === 0 &&
    blacklistedNames.value.length === 0,
)

const settleButtonText = computed(() => {
  if (!canProceedSettle.value) {
    return props.skipTea ? '预览并纯清包（不扣茶）' : '预览并清包'
  }
  const n = resolvedWinnerIds.value.length
  const t = resolvedTeaOnlyIds.value.length
  if (props.skipTea) {
    return `预览并纯清包·不扣茶（${n}V${n}）`
  }
  return t > 0 ? `预览并清包（${n}V${n} + ${t}发包）` : `预览并清包（${n}V${n}）`
})

function buildSlot(item: AiPlayerItem): MatchSlot {
  const picked =
    item.status === 'matched' && item.matched_player ? item.matched_player : null
  const cands = [...item.candidates]
  if (picked && !cands.some((c) => c.player.id === picked.id)) {
    cands.unshift({ player: picked, score: item.confidence ?? 1 })
  }
  return {
    key: `slot-${++seq}`,
    rawName: item.raw_name,
    playerId: picked?.id ?? null,
    selectedPlayer: picked,
    candidates: cands,
    useManualSearch: cands.length === 0,
  }
}

function candidateLabel(c: AiCandidate): string {
  const p = c.player
  const tag = p.is_blacklisted ? ' · 黑名单' : ''
  return `${p.game_id}（${Math.round(c.score * 100)}%）· ¥${formatBalance(p.balance_cents, p.bonus_cents, p.deposit_cents)}${tag}`
}

function onPickCandidate(slot: MatchSlot, id: number | null) {
  if (!id) {
    slot.playerId = null
    slot.selectedPlayer = null
    return
  }
  const cand = slot.candidates.find((c) => c.player.id === id)
  slot.playerId = id
  slot.selectedPlayer = cand?.player ?? null
}

function onPickManual(slot: MatchSlot, opt: PlayerOption | null) {
  slot.playerId = opt?.id ?? null
  slot.selectedPlayer = opt
}

function appendManualSlot(side: 'win' | 'loss' | 'tea', opt: PlayerOption | null) {
  if (!opt) return
  if (totalSlotCount.value >= 10) {
    ElMessage.warning('单局参与总人数最多 10 人')
    return
  }
  const target = side === 'win' ? winners.value : side === 'loss' ? losers.value : teaOnly.value
  target.push({
    key: `slot-${++seq}`,
    rawName: opt.game_id,
    playerId: opt.id,
    selectedPlayer: opt,
    candidates: [],
    useManualSearch: true,
  })
}

function allUsedIdsExcept(currentId: number | null): number[] {
  return allResolvedIds.value.filter((id) => id !== currentId)
}

function slotGroup(side: 'win' | 'loss' | 'tea') {
  if (side === 'win') return winners.value
  if (side === 'loss') return losers.value
  return teaOnly.value
}

function moveSlot(from: 'win' | 'loss' | 'tea', to: 'win' | 'loss' | 'tea', index: number) {
  if (from === to) return
  const src = slotGroup(from)
  const dst = slotGroup(to)
  if ((to === 'win' || to === 'loss') && dst.length >= 5) {
    ElMessage.warning(`${to === 'win' ? '胜方' : '败方'}最多 5 人`)
    return
  }
  const [removed] = src.splice(index, 1)
  if (removed) dst.push(removed)
}

function moveToTeaOnly(from: 'win' | 'loss', index: number) {
  moveSlot(from, 'tea', index)
}

function removeSlot(side: 'win' | 'loss' | 'tea', index: number) {
  slotGroup(side).splice(index, 1)
}

function swapSides() {
  const prevWin = winners.value
  winners.value = losers.value
  losers.value = prevWin
}

async function quickCreate(slot: MatchSlot) {
  const name = slot.rawName.trim()
  if (!name || creatingKey.value) return
  creatingKey.value = slot.key
  try {
    const created = await playerApi.create({ game_id: name })
    const refPlayer: AiPlayerRef = {
      id: created.id,
      game_id: created.game_id,
      account: created.account,
      deposit_cents: created.deposit_cents,
      bonus_cents: created.bonus_cents,
      balance_cents: created.balance_cents,
      is_blacklisted: created.is_blacklisted,
    }
    slot.candidates.unshift({ player: refPlayer, score: 1 })
    slot.playerId = created.id
    slot.selectedPlayer = refPlayer
    slot.useManualSearch = false
    app.notifyPlayerCreated()
    ElMessage.success(`已建档玩家「${created.game_id}」`)
  } finally {
    creatingKey.value = null
  }
}

function releasePreview() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = ''
}

function reset() {
  controller?.abort()
  recognizing.value = false
  releasePreview()
  sourceFile.value = null
  fileName.value = ''
  errorText.value = ''
  result.value = null
  winners.value = []
  losers.value = []
  teaOnly.value = []
}

function pick() {
  if (recognizing.value) return
  fileInput.value?.click()
}

function onInput(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) void recognize(file)
}

function onDrop(event: DragEvent) {
  dragging.value = false
  if (recognizing.value) return
  const file = event.dataTransfer?.files?.[0]
  if (file) void recognize(file)
}

function onPaste(event: ClipboardEvent) {
  if (!props.modelValue || settleConfirmOpen.value || recognizing.value) return
  const file = Array.from(event.clipboardData?.files || []).find((item) =>
    item.type.startsWith('image/'),
  )
  if (!file) return
  event.preventDefault()
  void recognize(file)
}

function validate(file: File): boolean {
  if (!IMAGE_TYPES.includes(file.type) && !/\.(jpe?g|png|webp|gif)$/i.test(file.name)) {
    ElMessage.warning('请上传 jpg、png、webp 或 gif 图片')
    return false
  }
  if (file.size > MAX_BYTES) {
    ElMessage.warning('图片不能超过 5MB')
    return false
  }
  return true
}

async function recognize(file: File) {
  if (!validate(file)) return
  controller?.abort()
  controller = new AbortController()
  releasePreview()
  sourceFile.value = file
  previewUrl.value = URL.createObjectURL(file)
  fileName.value = file.name
  errorText.value = ''
  result.value = null
  recognizing.value = true
  try {
    const res = await aiApi.recognizeMatch(file, controller.signal)
    result.value = res
    winners.value = res.winners.map(buildSlot)
    losers.value = res.losers.map(buildSlot)
    teaOnly.value = []
  } catch (err: any) {
    if (err?.name === 'CanceledError' || err?.code === 'ERR_CANCELED') return
    errorText.value = err?.response?.data?.detail || err?.message || '战绩图识别失败'
  } finally {
    recognizing.value = false
  }
}

function onSettleDone(session: SessionRow, syncToTable: boolean) {
  const syncIds = syncToTable ? [...allResolvedIds.value] : undefined
  emit('settled', session, syncIds)
  emit('update:modelValue', false)
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      window.addEventListener('paste', onPaste)
    } else {
      window.removeEventListener('paste', onPaste)
      settleConfirmOpen.value = false
      reset()
    }
  },
)

onUnmounted(() => {
  window.removeEventListener('paste', onPaste)
  reset()
})
</script>

<style scoped>
.msd-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.msd-dropzone {
  border: 1.5px dashed var(--app-border-strong);
  border-radius: var(--app-radius-md);
  background: var(--app-bg-subtle);
  padding: 16px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.msd-dropzone:hover,
.msd-dropzone.is-dragging {
  border-color: var(--app-primary);
  background: var(--app-bg-hover);
}

.msd-drop-inner {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--app-text-main);
  font-size: 13.5px;
  text-align: left;
}

.msd-preview-bar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.msd-thumb {
  width: 72px;
  height: 48px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid var(--app-border);
}

.msd-preview-meta {
  flex: 1;
  min-width: 0;
  font-size: 13px;
}

.msd-warnings {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.msd-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.msd-counts {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  font-weight: 600;
}

.cnt.win {
  color: var(--el-color-success);
}

.cnt.loss {
  color: var(--el-color-danger);
}

.cnt.tea {
  color: var(--el-color-warning-dark-2, #b88230);
}

.cnt.err {
  color: var(--el-color-danger);
}

.msd-columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.msd-col {
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md);
  background: var(--app-bg-panel);
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.msd-col-win {
  border-top: 3px solid var(--el-color-success);
}

.msd-col-loss {
  border-top: 3px solid var(--el-color-danger);
}

.msd-col-tea {
  border-top: 3px solid var(--el-color-warning);
}

.msd-tea-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.msd-col-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}

.msd-items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.msd-slot {
  padding: 8px 10px;
  border-radius: var(--app-radius-sm, 8px);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.msd-slot.is-unmatched {
  border-color: rgba(230, 162, 60, 0.7);
}

.msd-slot.is-dup,
.msd-slot.is-black {
  border-color: rgba(245, 108, 108, 0.8);
  background: rgba(245, 108, 108, 0.08);
}

.msd-slot-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.msd-raw {
  font-weight: 600;
  font-size: 12.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.msd-slot-ops {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: none;
}

.msd-switch-search {
  display: flex;
  justify-content: flex-end;
}

.msd-add-row {
  padding-top: 2px;
}

@media (max-width: 768px) {
  .msd-columns,
  .msd-tea-grid {
    grid-template-columns: 1fr;
  }
}
</style>
