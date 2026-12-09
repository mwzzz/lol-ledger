<template>
  <el-dialog
    :model-value="modelValue"
    title="频道收支设置"
    width="560px"
    :close-on-click-modal="false"
    @update:model-value="close"
  >
    <el-tabs v-model="activeTab">
      <el-tab-pane label="支出原因与默认金额" name="presets">
        <p class="muted small tab-hint">
          「记一笔」选择支出原因时自动带出默认金额（提交前仍可临时手改）。已有历史记录不受后续改动影响。
        </p>

        <div class="preset-list">
          <div class="preset-head">
            <span class="col-default">默认</span>
            <span class="col-name">支出原因名称</span>
            <span class="col-amount">默认金额（元，可留空）</span>
            <span class="col-ops">排序 / 删除</span>
          </div>

          <div v-for="(row, idx) in presetRows" :key="row.uid" class="preset-row">
            <label class="col-default radio-cell" title="打开「记一笔」时默认选中这一项">
              <input
                v-model="defaultKey"
                type="radio"
                name="cf-default-preset"
                :value="row.uid"
              />
            </label>
            <el-input
              v-model="row.label"
              class="col-name"
              maxlength="40"
              placeholder="例如：7连败 / 辅助三胜"
            />
            <el-input
              v-model="row.default_yuan"
              class="col-amount"
              placeholder="留空则手填"
              clearable
            />
            <div class="col-ops ops-btns">
              <el-button
                link
                size="small"
                :icon="ArrowUp"
                :disabled="idx === 0"
                title="上移"
                @click="moveRow(idx, -1)"
              />
              <el-button
                link
                size="small"
                :icon="ArrowDown"
                :disabled="idx === presetRows.length - 1"
                title="下移"
                @click="moveRow(idx, 1)"
              />
              <el-button
                link
                size="small"
                type="danger"
                :icon="Delete"
                title="删除"
                @click="removeRow(idx)"
              />
            </div>
          </div>

          <div class="preset-row fixed-other">
            <label class="col-default radio-cell" title="设为默认选中「其他」">
              <input
                v-model="defaultKey"
                type="radio"
                name="cf-default-preset"
                value="__other__"
              />
            </label>
            <span class="col-name muted">其他（系统固定兜底项，不可删除）</span>
            <span class="col-amount muted small">无默认金额（手填）</span>
            <span class="col-ops muted small">固定项</span>
          </div>
        </div>

        <div class="add-row-bar">
          <el-button size="small" :icon="Plus" @click="addRow">新增预设项</el-button>
        </div>
      </el-tab-pane>

      <el-tab-pane label="期初结余" name="opening">
        <p class="muted small tab-hint">
          期初结余用于衔接系统启用【频道收支】前已有的历史结存余额（支持正数、0 或负数），会计入「频道当前总余额」，不混入本月/区间收入。
        </p>
        <el-form label-width="98px">
          <el-form-item label="期初金额(元)" required>
            <el-input
              v-model="openingYuan"
              placeholder="例如 5000 或 -200 或 0"
            />
          </el-form-item>
          <el-form-item label="备注">
            <el-input
              v-model="openingNote"
              maxlength="200"
              placeholder="可选，如：截至 12月7日 账面结余"
            />
          </el-form-item>
        </el-form>
      </el-tab-pane>
    </el-tabs>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">保存设置</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ArrowDown, ArrowUp, Delete, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { ref, watch } from 'vue'

import { channelFinanceApi } from '@/api'
import type { ChannelFinanceConfig, ChannelFinanceExpensePreset } from '@/api/types'
import { formatCents, parseYuan } from '@/utils/money'

interface PresetRow {
  uid: string
  label: string
  default_yuan: string
}

const OTHER_KEY = '__other__'

const props = defineProps<{
  modelValue: boolean
  config: ChannelFinanceConfig
  initialTab?: 'presets' | 'opening'
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'saved'): void
}>()

const activeTab = ref<'presets' | 'opening'>('presets')
const presetRows = ref<PresetRow[]>([])
const defaultKey = ref<string>(OTHER_KEY)
const openingYuan = ref('0.00')
const openingNote = ref('')
const saving = ref(false)

function nextUid(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function parseSignedYuan(input: string): number | null {
  const text = input.trim()
  if (!text) return null
  if (text.startsWith('-')) {
    const abs = parseYuan(text.slice(1))
    return abs === null ? null : -abs
  }
  if (text.startsWith('+')) {
    return parseYuan(text.slice(1))
  }
  return parseYuan(text)
}

function hydrateFromProps() {
  activeTab.value = props.initialTab || 'presets'
  openingYuan.value = formatCents(props.config.opening_balance_cents || 0)
  openingNote.value = props.config.opening_note || ''

  const rows: PresetRow[] = (props.config.expense_presets || []).map((item) => ({
    uid: nextUid(),
    label: item.label,
    default_yuan:
      item.default_amount_cents !== null && item.default_amount_cents !== undefined
        ? formatCents(item.default_amount_cents)
        : '',
  }))
  presetRows.value = rows

  const defLabel = props.config.default_expense_preset || ''
  if (defLabel === '其他') {
    defaultKey.value = OTHER_KEY
  } else {
    const matched = rows.find((r) => r.label === defLabel)
    defaultKey.value = matched ? matched.uid : rows[0]?.uid || OTHER_KEY
  }
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) {
      hydrateFromProps()
    }
  },
)

function addRow() {
  if (presetRows.value.length >= 30) {
    ElMessage.warning('最多配置 30 项支出预设')
    return
  }
  const row: PresetRow = { uid: nextUid(), label: '', default_yuan: '' }
  presetRows.value.push(row)
  if (defaultKey.value === OTHER_KEY && presetRows.value.length === 1) {
    defaultKey.value = row.uid
  }
}

function moveRow(index: number, delta: number) {
  const target = index + delta
  if (target < 0 || target >= presetRows.value.length) return
  const list = presetRows.value
  const current = list[index]
  const swapped = list[target]
  if (!current || !swapped) return
  list[index] = swapped
  list[target] = current
}

function removeRow(index: number) {
  const [removed] = presetRows.value.splice(index, 1)
  if (removed && defaultKey.value === removed.uid) {
    defaultKey.value = presetRows.value[0]?.uid || OTHER_KEY
  }
}

function close() {
  if (saving.value) return
  emit('update:modelValue', false)
}

async function submit() {
  const seen = new Set<string>()
  const presetsPayload: ChannelFinanceExpensePreset[] = []
  let resolvedDefault = '其他'

  for (const row of presetRows.value) {
    const cleanLabel = row.label.trim()
    if (!cleanLabel) {
      activeTab.value = 'presets'
      ElMessage.warning('预设原因名称不能为空')
      return
    }
    if (cleanLabel === '其他') {
      activeTab.value = 'presets'
      ElMessage.warning('「其他」为系统固定兜底项，请使用其他名称或删除该行')
      return
    }
    if (seen.has(cleanLabel)) {
      activeTab.value = 'presets'
      ElMessage.warning(`预设原因名称重复：${cleanLabel}`)
      return
    }
    seen.add(cleanLabel)

    let defaultCents: number | null = null
    const yuanText = row.default_yuan.trim()
    if (yuanText) {
      const parsed = parseYuan(yuanText)
      if (parsed === null || parsed <= 0) {
        activeTab.value = 'presets'
        ElMessage.warning(`「${cleanLabel}」的默认金额需留空或填写大于 0 的金额`)
        return
      }
      defaultCents = parsed
    }

    if (row.uid === defaultKey.value) {
      resolvedDefault = cleanLabel
    }
    presetsPayload.push({
      label: cleanLabel,
      default_amount_cents: defaultCents,
    })
  }

  if (defaultKey.value === OTHER_KEY) {
    resolvedDefault = '其他'
  } else if (resolvedDefault === '其他' && presetsPayload.length) {
    resolvedDefault = presetsPayload[0]?.label || '其他'
  }

  const openingCents = parseSignedYuan(openingYuan.value)
  if (openingCents === null) {
    activeTab.value = 'opening'
    ElMessage.warning('期初结余请输入合法金额（支持正数、0 或负数，最多两位小数）')
    return
  }

  saving.value = true
  try {
    await channelFinanceApi.updateConfig({
      opening_balance_cents: openingCents,
      opening_note: openingNote.value.trim(),
      expense_presets: presetsPayload,
      default_expense_preset: resolvedDefault,
    })
    ElMessage.success('频道收支设置已保存')
    emit('saved')
    emit('update:modelValue', false)
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.tab-hint {
  margin: 0 0 12px;
  line-height: 1.5;
}

.preset-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.preset-head,
.preset-row {
  display: grid;
  grid-template-columns: 44px minmax(0, 1.3fr) minmax(0, 1fr) 92px;
  align-items: center;
  gap: 8px;
}

.preset-head {
  font-size: 12px;
  color: var(--app-text-muted);
  padding: 0 2px;
}

.preset-row.fixed-other {
  padding: 6px 2px;
  border-radius: 6px;
  background: var(--app-bg-subtle);
}

.radio-cell {
  display: flex;
  justify-content: center;
  cursor: pointer;
}

.ops-btns {
  display: flex;
  align-items: center;
  gap: 2px;
}

.col-ops {
  text-align: center;
}

.add-row-bar {
  margin-top: 12px;
}
</style>
