<template>
  <el-dialog
    :model-value="modelValue"
    :title="skipTea ? '纯清包结算确认（不扣茶水）' : '记账清包结算确认'"
    width="860px"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    class="settle-dialog"
    @update:model-value="(val: boolean) => !saving && emit('update:modelValue', val)"
  >
    <div class="sd-body">
      <div class="sd-rate-bar">
        <span class="sd-rate-label">本局档位</span>
        <div class="sd-rate-chips">
          <button
            v-for="preset in SETTLE_PRESETS"
            :key="`${preset.stake}-${preset.tea}`"
            type="button"
            class="sd-rate-chip"
            :class="{ 'is-active': isPresetActive(preset) }"
            :disabled="saving"
            @click="applySettlePreset(preset)"
          >
            {{
              skipTea
                ? `${formatYuanShort(preset.stake)}元`
                : `${formatYuanShort(preset.stake)}元/${formatYuanShort(preset.tea)}茶`
            }}
          </button>
        </div>
        <div class="sd-rate-field">
          <span class="muted small">本金</span>
          <el-input
            v-model="stakeInput"
            size="small"
            class="sd-rate-input"
            :disabled="saving"
            autocomplete="off"
          >
            <template #prefix>¥</template>
          </el-input>
        </div>
        <div class="sd-rate-field">
          <span class="muted small">茶水</span>
          <el-input
            :model-value="skipTea ? '0' : teaInput"
            size="small"
            class="sd-rate-input"
            :disabled="saving || skipTea"
            autocomplete="off"
            @update:model-value="(val: string) => (teaInput = val)"
          >
            <template #prefix>¥</template>
          </el-input>
        </div>
        <span v-if="!feeValid" class="sd-rate-err small">
          {{ skipTea ? '本金须 > 0' : '本金须 > 0，茶水须 ≥ 0' }}
        </span>
        <span v-else class="muted small">仅本局生效</span>
      </div>

      <div v-loading="loading" class="sd-preview-wrap">
      <template v-if="errorText">
        <el-alert :title="errorText" type="error" show-icon :closable="false" />
      </template>

      <template v-else-if="preview">
        <div v-if="skipTea" class="sd-banner sd-banner-warn">
          <el-icon><WarningFilled /></el-icon>
          <div>
            <b>纯清包模式（不扣茶水、不计局数）：</b>本次仅对胜负双方划转
            ±¥{{ formatCents(preview.stake_cents) }} 现金押金，全员茶水 ¥0（含专属茶水），不增加玩家局数与看板场次，<b>请确认已通过「开一局」扣过茶水</b>。
          </div>
        </div>

        <div v-if="preview.external_game_duplicate" class="sd-banner sd-banner-danger">
          <el-icon><WarningFilled /></el-icon>
          <div>
            <b>该对局已清包过：</b>未撤回记录中已存在相同战绩局号
            <span v-if="preview.external_game_duplicate_name">「{{ preview.external_game_duplicate_name }}」</span>
            ，请确认是否真的需要再次结算！
          </div>
        </div>

        <div v-if="preview.recent_duplicate" class="sd-banner sd-banner-warn">
          <el-icon><WarningFilled /></el-icon>
          <div>
            <b>疑似重复清包：</b>最近 2 分钟内已结算过相同阵容与胜负的场次
            <span v-if="preview.duplicate_session_name">「{{ preview.duplicate_session_name }}」</span>
            ，请确认不是重复提交。
          </div>
        </div>

        <div v-if="preview.negative_count > 0" class="sd-banner sd-banner-danger">
          <el-icon><WarningFilled /></el-icon>
          <div>
            <b>负余额提醒：</b>本次清包后将有 <b>{{ preview.negative_count }}</b> 位玩家余额为负（{{
              preview.negative_players.join('、')
            }}），允许先行结算欠费，提交时需二次确认。
          </div>
        </div>

        <div class="sd-summary">
          <div class="sd-stat">
            <span class="muted">本局规模</span>
            <b>{{ scaleLabel }}</b>
          </div>
          <div class="sd-stat">
            <span class="muted">单局本金</span>
            <b>¥{{ formatCents(preview.stake_cents) }}</b>
          </div>
          <div v-if="skipTea" class="sd-stat">
            <span class="muted">茶水模式</span>
            <b style="color: var(--el-color-warning-dark-2, #b88230)">纯清包（全员 ¥0 · 不计局数）</b>
          </div>
          <template v-else>
            <div class="sd-stat">
              <span class="muted">默认茶水</span>
              <b>¥{{ formatCents(preview.tea_fee_cents) }}/人</b>
            </div>
            <div class="sd-stat">
              <span class="muted">实扣茶水合计</span>
              <b>¥{{ formatCents(preview.tea_total_cents) }}</b>
            </div>
            <div v-if="preview.bonus_deduct_total_cents > 0" class="sd-stat">
              <span class="muted">赠金抵扣茶水</span>
              <b class="bonus-text">¥{{ formatCents(preview.bonus_deduct_total_cents) }}</b>
            </div>
          </template>
        </div>

        <div class="sd-sides">
          <div class="sd-side sd-side-win">
            <div class="sd-side-head">
              <span class="side-badge win">胜方（{{ preview.winners.length }} 人）</span>
              <span class="muted small">
                {{
                  skipTea
                    ? `现金 +¥${formatCents(preview.stake_cents)}（不扣茶水）`
                    : `现金 +¥${formatCents(preview.stake_cents)} − 茶水`
                }}
              </span>
            </div>
            <div class="sd-rows">
              <div
                v-for="item in preview.winners"
                :key="item.player_id"
                class="sd-row"
                :class="{ 'is-negative': item.negative }"
              >
                <div class="sd-row-top">
                  <div class="sd-name-wrap">
                    <span class="sd-name">{{ item.game_id }}</span>
                    <span v-if="item.account" class="sd-rank">{{ item.account }}</span>
                    <el-tag v-if="item.tea_free" type="success" size="small" effect="plain">免茶水</el-tag>
                    <el-tag v-else-if="item.custom_tea" type="warning" size="small" effect="plain">
                      专属茶水 ¥{{ formatCents(item.tea_fee_cents) }}
                    </el-tag>
                    <el-tag v-if="item.negative" type="danger" size="small" effect="dark">欠费</el-tag>
                  </div>
                  <span class="sd-net win">{{ formatChange(item.net_cents) }}</span>
                </div>
                <div class="sd-row-sub">
                  <span>茶水 ¥{{ formatCents(item.tea_fee_cents) }}</span>
                  <span v-if="item.bonus_deduct_cents > 0">
                    （赠金抵 ¥{{ formatCents(item.bonus_deduct_cents) }}）
                  </span>
                  <span>·</span>
                  <span>战前 ¥{{ formatCents(item.before_cents) }}</span>
                  <span>→</span>
                  <span :class="{ 'neg-val': item.negative }">
                    战后 <b>¥{{ formatCents(item.after_cents) }}</b>
                  </span>
                </div>
              </div>
            </div>
          </div>

          <div class="sd-side sd-side-loss">
            <div class="sd-side-head">
              <span class="side-badge loss">败方（{{ preview.losers.length }} 人）</span>
              <span class="muted small">
                {{
                  skipTea
                    ? `现金 −¥${formatCents(preview.stake_cents)}（不扣茶水）`
                    : `现金 −¥${formatCents(preview.stake_cents)} − 茶水`
                }}
              </span>
            </div>
            <div class="sd-rows">
              <div
                v-for="item in preview.losers"
                :key="item.player_id"
                class="sd-row"
                :class="{ 'is-negative': item.negative }"
              >
                <div class="sd-row-top">
                  <div class="sd-name-wrap">
                    <span class="sd-name">{{ item.game_id }}</span>
                    <span v-if="item.account" class="sd-rank">{{ item.account }}</span>
                    <el-tag v-if="item.tea_free" type="success" size="small" effect="plain">免茶水</el-tag>
                    <el-tag v-else-if="item.custom_tea" type="warning" size="small" effect="plain">
                      专属茶水 ¥{{ formatCents(item.tea_fee_cents) }}
                    </el-tag>
                    <el-tag v-if="item.negative" type="danger" size="small" effect="dark">欠费</el-tag>
                  </div>
                  <span class="sd-net loss">{{ formatChange(item.net_cents) }}</span>
                </div>
                <div class="sd-row-sub">
                  <span>茶水 ¥{{ formatCents(item.tea_fee_cents) }}</span>
                  <span v-if="item.bonus_deduct_cents > 0">
                    （赠金抵 ¥{{ formatCents(item.bonus_deduct_cents) }}）
                  </span>
                  <span>·</span>
                  <span>战前 ¥{{ formatCents(item.before_cents) }}</span>
                  <span>→</span>
                  <span :class="{ 'neg-val': item.negative }">
                    战后 <b>¥{{ formatCents(item.after_cents) }}</b>
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-if="preview.tea_only?.length" class="sd-side sd-side-tea">
          <div class="sd-side-head">
            <span class="side-badge tea">发包·只扣茶水（{{ preview.tea_only.length }} 人）</span>
            <span class="muted small">仅扣本局茶水与加局数，不加减清包本金</span>
          </div>
          <div class="sd-rows sd-rows-tea">
            <div
              v-for="item in preview.tea_only"
              :key="item.player_id"
              class="sd-row"
              :class="{ 'is-negative': item.negative }"
            >
              <div class="sd-row-top">
                <div class="sd-name-wrap">
                  <span class="sd-name">{{ item.game_id }}</span>
                  <span v-if="item.account" class="sd-rank">{{ item.account }}</span>
                  <el-tag v-if="item.tea_free" type="success" size="small" effect="plain">免茶水</el-tag>
                  <el-tag v-else-if="item.custom_tea" type="warning" size="small" effect="plain">
                    专属茶水 ¥{{ formatCents(item.tea_fee_cents) }}
                  </el-tag>
                  <el-tag v-if="item.negative" type="danger" size="small" effect="dark">欠费</el-tag>
                </div>
                <span class="sd-net tea">
                  {{ item.net_cents === 0 ? '¥0.00' : formatChange(item.net_cents) }}
                </span>
              </div>
              <div class="sd-row-sub">
                <span>茶水 ¥{{ formatCents(item.tea_fee_cents) }}</span>
                <span v-if="item.bonus_deduct_cents > 0">
                  （赠金抵 ¥{{ formatCents(item.bonus_deduct_cents) }}）
                </span>
                <span>·</span>
                <span>战前 ¥{{ formatCents(item.before_cents) }}</span>
                <span>→</span>
                <span :class="{ 'neg-val': item.negative }">
                  战后 <b>¥{{ formatCents(item.after_cents) }}</b>
                </span>
              </div>
            </div>
          </div>
        </div>

        <div class="sd-meta-inputs">
          <el-input
            v-model="sessionName"
            placeholder="场次名称（留空自动编号）"
            maxlength="64"
            clearable
            :disabled="saving"
          />
          <el-input
            v-model="sessionNote"
            placeholder="可选备注（如房号/场次说明）"
            maxlength="200"
            clearable
            :disabled="saving"
          />
        </div>

        <div
          v-if="
            syncablePlayerIds &&
            (skipTea
              ? syncablePlayerIds.length >= 2 && syncablePlayerIds.length <= 10
              : syncablePlayerIds.length === 10)
          "
          class="sd-sync-opt"
        >
          <el-checkbox v-model="syncToTable" :disabled="saving">
            清包后将这 {{ syncablePlayerIds.length }} 位玩家同步到当前房间{{ activeTableName ? `「${activeTableName}」` : '' }}
          </el-checkbox>
        </div>
      </template>
      </div>
    </div>

    <template #footer>
      <el-button :disabled="saving" @click="emit('update:modelValue', false)">取消</el-button>
      <el-button
        :type="skipTea ? 'warning' : 'primary'"
        :loading="saving"
        :disabled="loading || !feeValid || !preview || !!errorText"
        @click="submitSettle"
      >
        {{ skipTea ? '确认纯清包（不扣茶水）' : '确认一键清包' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { WarningFilled } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref, watch } from 'vue'

import { sessionApi, settingsApi } from '@/api'
import type { SessionRow, SettlePreviewPayload } from '@/api/types'
import { useAppStore } from '@/stores/app'
import { compressMatchImage } from '@/utils/imageCompress'
import { formatCents, formatChange, formatYuanShort, parseYuan } from '@/utils/money'

const app = useAppStore()

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    winnerIds: number[]
    loserIds: number[]
    teaOnlyIds?: number[]
    skipTea?: boolean
    syncablePlayerIds?: number[]
    defaultSyncToTable?: boolean
    activeTableName?: string
    matchImageFile?: File | null
    externalGameId?: string | null
    defaultNote?: string
    stakeCents?: number
    teaFeeCents?: number
  }>(),
  {
    teaOnlyIds: () => [],
    skipTea: false,
    syncablePlayerIds: () => [],
    defaultSyncToTable: false,
    activeTableName: '',
    matchImageFile: null,
    externalGameId: null,
    defaultNote: '',
    stakeCents: undefined,
    teaFeeCents: undefined,
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'settled', session: SessionRow, syncToTable: boolean): void
}>()

const loading = ref(false)
const saving = ref(false)
const errorText = ref('')
const preview = ref<SettlePreviewPayload | null>(null)
const sessionName = ref('')
const sessionNote = ref('')
const syncToTable = ref(false)

const SETTLE_PRESETS = [
  { stake: 2000, tea: 200 },
  { stake: 3000, tea: 300 },
]
const stakeInput = ref('30')
const teaInput = ref('3')
const feeInitialized = ref(false)
let previewTimer: number | undefined
let previewSeq = 0

const parsedStakeCents = computed(() => parseYuan(stakeInput.value))
const parsedTeaCents = computed(() => parseYuan(teaInput.value))
const feeValid = computed(() => {
  if (parsedStakeCents.value === null || parsedStakeCents.value <= 0) return false
  if (props.skipTea) return true
  return parsedTeaCents.value !== null && parsedTeaCents.value >= 0
})

function isPresetActive(preset: { stake: number; tea: number }) {
  if (parsedStakeCents.value !== preset.stake) return false
  return props.skipTea ? true : parsedTeaCents.value === preset.tea
}

function applySettlePreset(preset: { stake: number; tea: number }) {
  stakeInput.value = formatYuanShort(preset.stake)
  if (!props.skipTea) {
    teaInput.value = formatYuanShort(preset.tea)
  }
}

async function initFeesAndPreview() {
  feeInitialized.value = false
  let stake = props.stakeCents
  let tea = props.teaFeeCents
  if (stake === undefined || (!props.skipTea && tea === undefined)) {
    try {
      const s = await settingsApi.get()
      if (stake === undefined && Number.isFinite(s.settle_stake_cents) && (s.settle_stake_cents || 0) > 0) {
        stake = s.settle_stake_cents
      }
      if (!props.skipTea && tea === undefined && Number.isFinite(s.last_tea_cents) && s.last_tea_cents >= 0) {
        tea = s.last_tea_cents
      }
    } catch {
      /* 忽略配置拉取失败，回退默认 */
    }
  }
  stakeInput.value = formatYuanShort(stake !== undefined ? stake : 3000)
  teaInput.value = formatYuanShort(props.skipTea ? 0 : (tea !== undefined ? tea : 300))
  feeInitialized.value = true
  await loadPreview()
}

const scaleLabel = computed(() => {
  const base = `${props.winnerIds.length}V${props.loserIds.length}`
  if (props.skipTea) return `${base}（纯清包）`
  return props.teaOnlyIds.length > 0 ? `${base} + ${props.teaOnlyIds.length}发包` : base
})

async function loadPreview() {
  const seq = ++previewSeq
  const wLen = props.winnerIds.length
  const lLen = props.loserIds.length
  const tLen = props.skipTea ? 0 : props.teaOnlyIds.length
  if (
    wLen < 1 ||
    lLen < 1 ||
    wLen !== lLen ||
    wLen > 5 ||
    (!props.skipTea && wLen + lLen + tLen !== 10)
  ) {
    errorText.value = props.skipTea
      ? '纯清包局需满足胜负人数相等（1V1 ~ 5V5）'
      : '清包局必须满 10 人（含发包玩家）且胜负人数相等（1V1 ~ 5V5）'
    preview.value = null
    return
  }
  if (!feeValid.value) {
    preview.value = null
    errorText.value = ''
    loading.value = false
    return
  }
  loading.value = true
  errorText.value = ''
  try {
    const res = await sessionApi.previewSettle(
      props.winnerIds,
      props.loserIds,
      props.skipTea ? [] : props.teaOnlyIds,
      props.skipTea,
      props.externalGameId || null,
      {
        settle_stake_cents: parsedStakeCents.value,
        tea_fee_cents: props.skipTea ? 0 : parsedTeaCents.value,
      },
    )
    if (seq !== previewSeq) return
    preview.value = res
  } catch (err: any) {
    if (seq !== previewSeq) return
    preview.value = null
    errorText.value = err?.response?.data?.detail || err?.message || '预览失败，请检查玩家状态'
  } finally {
    if (seq === previewSeq) loading.value = false
  }
}

watch([parsedStakeCents, parsedTeaCents], () => {
  if (!props.modelValue || !feeInitialized.value) return
  window.clearTimeout(previewTimer)
  previewTimer = window.setTimeout(() => void loadPreview(), 250)
})

watch(
  () => props.modelValue,
  (open) => {
    window.clearTimeout(previewTimer)
    if (open) {
      sessionName.value = ''
      sessionNote.value = props.defaultNote || ''
      syncToTable.value = Boolean(props.defaultSyncToTable)
      void initFeesAndPreview()
    } else {
      feeInitialized.value = false
      previewSeq += 1
    }
  },
)

async function submitSettle() {
  if (!preview.value || saving.value) return
  if (
    preview.value.negative_count > 0 ||
    preview.value.recent_duplicate ||
    preview.value.external_game_duplicate
  ) {
    const warnings: string[] = []
    if (preview.value.external_game_duplicate) {
      warnings.push(
        `• 该对局已清包过（${preview.value.external_game_duplicate_name || ''}），请确认不是重复结算！`,
      )
    }
    if (preview.value.recent_duplicate) {
      warnings.push(
        `• 最近 2 分钟内已有相同阵容与胜负的场次「${preview.value.duplicate_session_name || ''}」，请确认非重复清包。`,
      )
    }
    if (preview.value.negative_count > 0) {
      const negList = [
        ...preview.value.winners,
        ...preview.value.losers,
        ...(preview.value.tea_only || []),
      ]
        .filter((item) => item.negative)
        .map((item) => `${item.game_id}（战后 ¥${formatCents(item.after_cents)}）`)
        .join('、')
      warnings.push(`• 清包后以下玩家余额为负：${negList}`)
    }
    try {
      await ElMessageBox.confirm(warnings.join('\n'), '请再次确认清包', {
        confirmButtonText: '确认清包',
        cancelButtonText: '返回检查',
        type: 'warning',
      })
    } catch {
      return
    }
  }

  saving.value = true
  try {
    let savedSession = await sessionApi.createSettle({
      winner_ids: props.winnerIds,
      loser_ids: props.loserIds,
      tea_only_ids: props.skipTea ? [] : props.teaOnlyIds,
      skip_tea: props.skipTea,
      external_game_id: props.externalGameId || null,
      settle_stake_cents: parsedStakeCents.value,
      tea_fee_cents: props.skipTea ? 0 : parsedTeaCents.value,
      name: sessionName.value.trim(),
      note: sessionNote.value.trim(),
    })
    if (props.matchImageFile) {
      try {
        const compressed = await compressMatchImage(props.matchImageFile)
        await sessionApi.uploadMatchImage(savedSession.id, compressed)
        savedSession = { ...savedSession, has_match_image: true, match_image_expired: false }
      } catch {
        ElMessage.warning('清包已入账，但战绩图留存失败')
      }
    }
    app.notifySessionCreated()
    ElMessage.success(
      props.skipTea
        ? `纯清包完成：「${savedSession.name}」（不扣茶水）`
        : `清包完成：「${savedSession.name}」，茶水 ¥${formatCents(savedSession.tea_total_cents)}`,
    )
    emit('settled', savedSession, syncToTable.value)
    emit('update:modelValue', false)
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.sd-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.sd-preview-wrap {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 120px;
}

.sd-rate-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 8px 12px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.sd-rate-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-main);
}

.sd-rate-chips {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.sd-rate-chip {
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

.sd-rate-chip:hover:not(:disabled) {
  border-color: var(--app-primary);
  color: var(--app-primary);
}

.sd-rate-chip.is-active {
  background: var(--app-primary-soft);
  border-color: var(--app-primary);
  color: var(--app-primary);
  font-weight: 600;
}

.sd-rate-field {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.sd-rate-input {
  width: 86px;
}

.sd-rate-err {
  color: var(--el-color-danger);
}

.sd-banner {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--app-radius-md);
  font-size: 13px;
  line-height: 1.5;
}

.sd-banner-warn {
  background: rgba(230, 162, 60, 0.12);
  border: 1px solid rgba(230, 162, 60, 0.4);
  color: var(--el-color-warning-dark-2, #b88230);
}

.sd-banner-danger {
  background: rgba(245, 108, 108, 0.12);
  border: 1px solid rgba(245, 108, 108, 0.45);
  color: var(--el-color-danger);
}

.sd-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding: 10px 14px;
  border-radius: var(--app-radius-md);
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.sd-stat {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 13px;
}

.sd-stat b {
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}

.bonus-text {
  color: var(--app-primary);
}

.sd-sides {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.sd-side {
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md);
  background: var(--app-bg-panel);
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sd-side-win {
  border-top: 3px solid var(--el-color-success);
}

.sd-side-loss {
  border-top: 3px solid var(--el-color-danger);
}

.sd-side-tea {
  border-top: 3px solid var(--el-color-warning);
}

.sd-rows-tea {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.sd-side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.side-badge {
  font-size: 13px;
  font-weight: 700;
}

.side-badge.win {
  color: var(--el-color-success);
}

.side-badge.loss {
  color: var(--el-color-danger);
}

.side-badge.tea {
  color: var(--el-color-warning-dark-2, #b88230);
}

.sd-rows {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sd-row {
  padding: 7px 10px;
  border-radius: var(--app-radius-sm, 8px);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
}

.sd-row.is-negative {
  border-color: rgba(245, 108, 108, 0.7);
  background: rgba(245, 108, 108, 0.09);
}

.sd-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sd-name-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}

.sd-name {
  font-weight: 650;
  font-size: 13px;
}

.sd-rank {
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  font-size: 11px;
  color: var(--app-text-muted);
  white-space: nowrap;
}

.sd-net {
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  font-size: 13.5px;
  white-space: nowrap;
}

.sd-net.win {
  color: var(--el-color-success);
}

.sd-net.loss {
  color: var(--el-color-danger);
}

.sd-net.tea {
  color: var(--el-color-warning-dark-2, #b88230);
}

.sd-row-sub {
  margin-top: 3px;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  font-size: 11.5px;
  color: var(--app-text-muted);
  font-variant-numeric: tabular-nums;
}

.neg-val {
  color: var(--el-color-danger);
}

.sd-meta-inputs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.sd-sync-opt {
  padding-top: 2px;
}

@media (max-width: 768px) {
  .sd-sides,
  .sd-rows-tea,
  .sd-meta-inputs {
    grid-template-columns: 1fr;
  }
}
</style>
