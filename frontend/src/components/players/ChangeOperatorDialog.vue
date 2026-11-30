<template>
  <el-dialog
    :model-value="modelValue"
    title="修改看板汇总归属"
    width="420px"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @update:model-value="close"
  >
    <div v-if="entry" class="entry-brief">
      <div class="eb-row">
        <span class="eb-name">{{ entry.player.game_id }}</span>
        <span class="eb-amount">+¥{{ formatCents(entry.amount_cents) }}</span>
      </div>
      <div class="eb-sub">
        <span>{{ formatShort(entry.created_at) }}</span>
        <span>· 流水操作人：{{ entry.operator?.display_name || '-' }}</span>
      </div>
      <div v-if="entry.summary_operator" class="eb-sub current-owner">
        当前看板汇总归属：<b>{{ entry.summary_operator.display_name }}</b>
      </div>
    </div>

    <el-form label-width="86px">
      <el-form-item label="汇总归属人" required>
        <el-select
          v-model="targetId"
          placeholder="选择本店在职账号"
          style="width: 100%"
          :loading="loadingOps"
        >
          <el-option
            v-for="op in candidates"
            :key="op.id"
            :label="op.isSelf ? `${op.display_name}（恢复本人）` : op.display_name"
            :value="op.id"
          >
            <span>{{ op.display_name }}</span>
            <span v-if="op.isSelf" class="op-self">恢复默认归属</span>
            <span v-else class="op-user">{{ op.username }}</span>
          </el-option>
        </el-select>
      </el-form-item>
    </el-form>

    <div class="hint">
      仅影响「经营看板 → 时段操作人汇总」，玩家流水、账本押金记录与顶部本班打卡仍按原操作人统计。
    </div>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="!targetId"
        @click="submit"
      >
        确认修改
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, ref, watch } from 'vue'

import { moneyApi, recordApi } from '@/api'
import type { LedgerEntryRow, OperatorOption } from '@/api/types'
import { useAppStore } from '@/stores/app'
import { formatShort } from '@/utils/datetime'
import { formatCents } from '@/utils/money'

const props = defineProps<{
  modelValue: boolean
  entry: LedgerEntryRow | null
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'saved', entry: LedgerEntryRow): void
}>()

const app = useAppStore()
const operators = ref<OperatorOption[]>([])
const loadingOps = ref(false)
const targetId = ref<number | null>(null)
const saving = ref(false)

const currentOwnerId = computed(
  () => props.entry?.summary_operator?.id ?? props.entry?.operator?.id ?? null,
)

const candidates = computed(() => {
  const selfId = props.entry?.operator?.id ?? null
  const active = operators.value
    .filter((op) => op.is_active && op.id !== currentOwnerId.value)
    .map((op) => ({ ...op, isSelf: selfId !== null && op.id === selfId }))
  // 如果当前已改给别人，把「恢复本人」排在第一位方便一键改回
  return active.sort((a, b) => Number(b.isSelf) - Number(a.isSelf))
})

watch(
  () => props.modelValue,
  async (visible) => {
    if (!visible) return
    targetId.value = null
    loadingOps.value = true
    try {
      operators.value = await recordApi.operators()
    } catch {
      operators.value = []
    } finally {
      loadingOps.value = false
    }
  },
)

function close() {
  if (saving.value) return
  emit('update:modelValue', false)
}

async function submit() {
  if (!props.entry || !targetId.value) return
  saving.value = true
  let succeeded = false
  try {
    const res = await moneyApi.changeOperator(props.entry.id, targetId.value)
    ElMessage.success('看板汇总归属已更新')
    void app.refreshToday()
    void app.refreshMyShift()
    emit('saved', res.entry)
    succeeded = true
  } finally {
    saving.value = false
  }
  if (succeeded) close()
}
</script>

<style scoped>
.entry-brief {
  padding: 10px 12px;
  margin-bottom: 16px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.eb-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.eb-name {
  font-weight: 600;
  font-size: 14px;
}

.eb-amount {
  font-weight: 650;
  color: var(--el-color-success);
  font-variant-numeric: tabular-nums;
}

.eb-sub {
  margin-top: 4px;
  font-size: 12px;
  color: var(--app-text-muted);
  display: flex;
  gap: 6px;
}

.current-owner {
  color: var(--el-color-primary);
}

.op-user {
  margin-left: 8px;
  font-size: 12px;
  color: var(--app-text-muted);
}

.op-self {
  margin-left: 8px;
  font-size: 11.5px;
  color: var(--el-color-primary);
}

.hint {
  font-size: 12px;
  color: var(--app-text-muted);
  line-height: 1.5;
  padding-left: 4px;
}
</style>
