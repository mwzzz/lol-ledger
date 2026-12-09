<template>
  <el-dialog
    :model-value="modelValue"
    :title="dialogTitle"
    width="530px"
    :close-on-click-modal="false"
    @update:model-value="close"
  >
    <el-form label-width="96px">
      <template v-if="mode === 'create'">
        <el-form-item label="收支类型" required>
          <el-radio-group v-model="form.kind" @change="onKindChange">
            <el-radio-button value="expense">记支出</el-radio-button>
            <el-radio-button value="income">其他收入</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <!-- 记支出：先选预设原因带出默认金额，再调金额与补充说明 -->
        <template v-if="form.kind === 'expense'">
          <el-form-item label="支出原因" required>
            <div class="preset-select-row">
              <el-select
                v-model="form.preset_label"
                placeholder="选择支出原因"
                style="flex: 1"
                @change="onPresetChange"
              >
                <el-option
                  v-for="item in presets"
                  :key="item.label"
                  :label="item.label"
                  :value="item.label"
                >
                  <div class="preset-option">
                    <span>{{ item.label }}</span>
                    <span class="muted small mono">
                      {{
                        item.default_amount_cents !== null
                          ? `¥${formatCents(item.default_amount_cents)}`
                          : '无默认'
                      }}
                    </span>
                  </div>
                </el-option>
                <el-option label="其他" value="其他">
                  <div class="preset-option">
                    <span>其他</span>
                    <span class="muted small">手填原因/金额</span>
                  </div>
                </el-option>
              </el-select>
              <el-button link type="primary" size="small" @click="emit('open-presets')">
                管理预设
              </el-button>
            </div>
          </el-form-item>

          <el-form-item label="金额(元)" required>
            <el-input
              v-model="form.amount_yuan"
              placeholder="选择原因自动带出，也可手动输入或修改"
              clearable
              @input="amountTouched = true"
            />
          </el-form-item>

          <el-form-item label="补充说明">
            <el-input
              v-model="form.reason"
              type="textarea"
              :rows="2"
              maxlength="240"
              show-word-limit
              :placeholder="expenseNotePlaceholder"
            />
          </el-form-item>
        </template>

        <!-- 其他收入：自由填写原因和金额 -->
        <template v-else>
          <el-form-item label="收入原因" required>
            <el-input
              v-model="form.reason"
              type="textarea"
              :rows="2"
              maxlength="300"
              show-word-limit
              placeholder="例如：频道赞助入账 / 活动剩余款项退回"
            />
          </el-form-item>

          <el-form-item label="金额(元)" required>
            <el-input
              v-model="form.amount_yuan"
              placeholder="请输入正数，如 120 或 88.50"
              clearable
            />
          </el-form-item>
        </template>
      </template>

      <template v-else>
        <div class="locked-banner">
          <div>
            <el-tag
              :type="entry?.kind === 'income' ? 'success' : 'danger'"
              size="small"
              effect="plain"
            >
              {{ entry?.kind === 'income' ? '其他收入' : '支出' }}
            </el-tag>
            <b class="locked-amount mono">¥{{ formatCents(entry?.amount_cents || 0) }}</b>
          </div>
          <span class="muted small">金额与类型提交后已锁定，如有误请先作废后重录</span>
        </div>

        <el-form-item label="原因/说明" required>
          <el-input
            v-model="form.reason"
            type="textarea"
            :rows="3"
            maxlength="300"
            show-word-limit
            placeholder="请输入原因或说明"
          />
        </el-form-item>
      </template>

      <el-form-item label="发生日期" required>
        <el-date-picker
          v-model="form.occurred_on"
          type="date"
          value-format="YYYY-MM-DD"
          format="YYYY-MM-DD"
          placeholder="选择日期"
          :clearable="false"
          style="width: 100%"
        />
      </el-form-item>

      <el-form-item label="经手人">
        <el-input
          v-model="form.handler_name"
          maxlength="64"
          placeholder="选填，实际付款或收款人（不填默认按登记人看）"
          clearable
        />
      </el-form-item>

      <el-form-item label="凭证图片">
        <div class="voucher-box">
          <div class="voucher-toolbar">
            <input
              ref="fileInputRef"
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif"
              multiple
              class="hidden-input"
              @change="onFileChange"
            />
            <el-button
              size="small"
              :disabled="totalVoucherCount >= MAX_VOUCHERS"
              @click="fileInputRef?.click()"
            >
              选择图片
            </el-button>
            <span class="muted small">
              选填，最多 {{ MAX_VOUCHERS }} 张，支持直接 <b>Ctrl+V</b> 粘贴截图（当前
              {{ totalVoucherCount }}/{{ MAX_VOUCHERS }}）
            </span>
          </div>

          <div
            v-if="visibleExisting.length || pendingItems.length"
            class="thumb-grid"
          >
            <div v-for="v in visibleExisting" :key="`e-${v.id}`" class="thumb-card">
              <img
                v-if="existingUrls[v.id]"
                :src="existingUrls[v.id]"
                :alt="v.file_name"
                @click="openPreviewUrl(existingUrls[v.id])"
              />
              <div v-else class="thumb-loading">加载中…</div>
              <button
                type="button"
                class="thumb-remove"
                title="移除这张凭证"
                @click="stageRemoveExisting(v.id)"
              >
                ×
              </button>
            </div>

            <div v-for="p in pendingItems" :key="p.uid" class="thumb-card pending">
              <img
                :src="p.previewUrl"
                :alt="p.file.name"
                @click="openPreviewUrl(p.previewUrl)"
              />
              <span class="pending-badge">待上传</span>
              <button
                type="button"
                class="thumb-remove"
                title="移除这张图片"
                @click="removePending(p.uid)"
              >
                ×
              </button>
            </div>
          </div>
        </div>
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">
        {{ mode === 'create' ? '确认登记' : '保存修改' }}
      </el-button>
    </template>
  </el-dialog>

  <el-image-viewer
    v-if="previewUrls.length"
    :url-list="previewUrls"
    @close="previewUrls = []"
  />
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'

import { channelFinanceApi } from '@/api'
import type { ChannelFinanceEntry, ChannelFinanceExpensePreset } from '@/api/types'
import { todayText } from '@/utils/datetime'
import { compressVoucherImage } from '@/utils/image'
import { formatCents, parseYuan } from '@/utils/money'

const MAX_VOUCHERS = 5
const OTHER_LABEL = '其他'

interface PendingItem {
  uid: string
  file: File
  previewUrl: string
}

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    mode: 'create' | 'edit'
    initialKind?: 'income' | 'expense'
    presets?: ChannelFinanceExpensePreset[]
    defaultPreset?: string
    entry?: ChannelFinanceEntry | null
  }>(),
  {
    initialKind: 'expense',
    presets: () => [],
    defaultPreset: '其他',
    entry: null,
  },
)

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'saved'): void
  (event: 'open-presets'): void
}>()

const form = reactive({
  kind: 'expense' as 'income' | 'expense',
  preset_label: OTHER_LABEL,
  amount_yuan: '',
  occurred_on: todayText(),
  reason: '',
  handler_name: '',
})

const fileInputRef = ref<HTMLInputElement | null>(null)
const saving = ref(false)
const amountTouched = ref(false)
const pendingItems = ref<PendingItem[]>([])
const removedIds = ref<number[]>([])
const existingUrls = reactive<Record<number, string>>({})
const previewUrls = ref<string[]>([])

const dialogTitle = computed(() =>
  props.mode === 'edit' ? '编辑频道收支 / 补传凭证' : '记一笔',
)

const expenseNotePlaceholder = computed(() =>
  form.preset_label === OTHER_LABEL
    ? '选填，如具体支出事项（不填则直接记为「其他」）'
    : `选填，如玩家 ID / 局数（不填则直接记为「${form.preset_label}」）`,
)

const visibleExisting = computed(() =>
  (props.entry?.vouchers || []).filter((v) => !removedIds.value.includes(v.id)),
)

const totalVoucherCount = computed(
  () => visibleExisting.value.length + pendingItems.value.length,
)

function applyPresetDefaultAmount(label: string) {
  amountTouched.value = false
  if (label === OTHER_LABEL) {
    form.amount_yuan = ''
    return
  }
  const matched = props.presets.find((item) => item.label === label)
  if (
    matched &&
    matched.default_amount_cents !== null &&
    matched.default_amount_cents !== undefined
  ) {
    form.amount_yuan = formatCents(matched.default_amount_cents)
  } else {
    form.amount_yuan = ''
  }
}

function resolveDefaultPresetLabel(): string {
  const def = (props.defaultPreset || '').trim()
  if (def === OTHER_LABEL) return OTHER_LABEL
  if (props.presets.some((item) => item.label === def)) return def
  return props.presets[0]?.label || OTHER_LABEL
}

function onPresetChange(label: string) {
  applyPresetDefaultAmount(label)
}

function onKindChange(nextKind: string | number | boolean | undefined) {
  amountTouched.value = false
  form.reason = ''
  if (nextKind === 'expense') {
    const label = resolveDefaultPresetLabel()
    form.preset_label = label
    applyPresetDefaultAmount(label)
  } else {
    form.amount_yuan = ''
  }
}

function cleanupLocalUrls() {
  for (const item of pendingItems.value) {
    URL.revokeObjectURL(item.previewUrl)
  }
  pendingItems.value = []
  for (const key of Object.keys(existingUrls)) {
    const id = Number(key)
    if (existingUrls[id]) {
      URL.revokeObjectURL(existingUrls[id])
      delete existingUrls[id]
    }
  }
  previewUrls.value = []
}

async function loadExistingThumbnails() {
  const vouchers = props.entry?.vouchers || []
  for (const v of vouchers) {
    try {
      const blob = await channelFinanceApi.fetchVoucherBlob(v.id)
      if (!props.modelValue) return
      existingUrls[v.id] = URL.createObjectURL(blob)
    } catch {
      /* 单张加载失败不阻塞对话框操作 */
    }
  }
}

function onPaste(event: ClipboardEvent) {
  if (!props.modelValue) return
  const items = event.clipboardData?.items
  if (!items) return
  const files: File[] = []
  for (let i = 0; i < items.length; i += 1) {
    const item = items[i]
    if (item && item.type.startsWith('image/')) {
      const file = item.getAsFile()
      if (file) files.push(file)
    }
  }
  if (files.length) {
    event.preventDefault()
    void enqueueFiles(files)
  }
}

watch(
  () => props.modelValue,
  (visible) => {
    cleanupLocalUrls()
    removedIds.value = []
    amountTouched.value = false
    if (!visible) {
      window.removeEventListener('paste', onPaste)
      return
    }
    window.addEventListener('paste', onPaste)
    if (props.mode === 'edit' && props.entry) {
      form.kind = props.entry.kind
      form.amount_yuan = formatCents(props.entry.amount_cents)
      form.occurred_on = props.entry.occurred_on || todayText()
      form.reason = props.entry.reason || ''
      form.handler_name = props.entry.handler_name || ''
      void loadExistingThumbnails()
    } else {
      form.kind = props.initialKind || 'expense'
      form.occurred_on = todayText()
      form.reason = ''
      form.handler_name = ''
      if (form.kind === 'expense') {
        const label = resolveDefaultPresetLabel()
        form.preset_label = label
        applyPresetDefaultAmount(label)
      } else {
        form.amount_yuan = ''
      }
    }
  },
)

// 管理预设在弹窗上方保存更新后，同步刷新下拉选项与未手改过的默认金额
watch(
  () => [props.presets, props.defaultPreset] as const,
  () => {
    if (!props.modelValue || props.mode !== 'create' || form.kind !== 'expense') return
    const stillValid =
      form.preset_label === OTHER_LABEL ||
      props.presets.some((item) => item.label === form.preset_label)
    if (!stillValid) {
      const fallback = resolveDefaultPresetLabel()
      form.preset_label = fallback
      applyPresetDefaultAmount(fallback)
      return
    }
    if (!amountTouched.value) {
      applyPresetDefaultAmount(form.preset_label)
    }
  },
  { deep: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('paste', onPaste)
  cleanupLocalUrls()
})

async function enqueueFiles(rawFiles: File[]) {
  const remaining = MAX_VOUCHERS - totalVoucherCount.value
  if (remaining <= 0) {
    ElMessage.warning(`每条记录最多上传 ${MAX_VOUCHERS} 张凭证图片`)
    return
  }
  const accepted = rawFiles.slice(0, remaining)
  if (rawFiles.length > remaining) {
    ElMessage.warning(`已达上限，仅保留前 ${remaining} 张图片`)
  }
  for (const raw of accepted) {
    if (!raw.type.startsWith('image/')) {
      ElMessage.warning(`已跳过非图片文件：${raw.name}`)
      continue
    }
    const processed = await compressVoucherImage(raw)
    if (processed.size > 5 * 1024 * 1024) {
      ElMessage.warning(`图片 ${raw.name} 压缩后仍超过 5 MB，请更换更小的图片`)
      continue
    }
    pendingItems.value.push({
      uid: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
      file: processed,
      previewUrl: URL.createObjectURL(processed),
    })
  }
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const files = input.files ? Array.from(input.files) : []
  input.value = ''
  if (files.length) {
    void enqueueFiles(files)
  }
}

function stageRemoveExisting(voucherId: number) {
  if (!removedIds.value.includes(voucherId)) {
    removedIds.value.push(voucherId)
  }
}

function removePending(uid: string) {
  const idx = pendingItems.value.findIndex((x) => x.uid === uid)
  if (idx >= 0) {
    const [removed] = pendingItems.value.splice(idx, 1)
    if (removed) URL.revokeObjectURL(removed.previewUrl)
  }
}

function openPreviewUrl(url: string) {
  const list: string[] = []
  for (const v of visibleExisting.value) {
    if (existingUrls[v.id]) list.push(existingUrls[v.id])
  }
  for (const p of pendingItems.value) {
    list.push(p.previewUrl)
  }
  const idx = list.indexOf(url)
  previewUrls.value = idx > 0 ? [...list.slice(idx), ...list.slice(0, idx)] : list
}

function close() {
  if (saving.value) return
  emit('update:modelValue', false)
}

function buildFinalReason(): string | null {
  const note = form.reason.trim()
  if (props.mode === 'edit') {
    if (!note) {
      ElMessage.warning('请填写原因或说明')
      return null
    }
    return note
  }
  if (form.kind === 'income') {
    if (!note) {
      ElMessage.warning('请填写收入原因或说明')
      return null
    }
    return note
  }
  if (form.preset_label === OTHER_LABEL) {
    return note || OTHER_LABEL
  }
  return note ? `${form.preset_label} · ${note}` : form.preset_label
}

async function submit() {
  if (!form.occurred_on) {
    ElMessage.warning('请选择发生日期')
    return
  }

  let amountCents = 0
  if (props.mode === 'create') {
    const parsed = parseYuan(form.amount_yuan)
    if (parsed === null || parsed <= 0) {
      ElMessage.warning('请输入大于 0 的金额')
      return
    }
    amountCents = parsed
  }

  const finalReason = buildFinalReason()
  if (!finalReason) return

  saving.value = true
  try {
    let targetId: number
    if (props.mode === 'create') {
      const created = await channelFinanceApi.createEntry({
        kind: form.kind,
        amount_cents: amountCents,
        occurred_on: form.occurred_on,
        reason: finalReason,
        handler_name: form.handler_name.trim(),
      })
      targetId = created.id
    } else {
      if (!props.entry) return
      targetId = props.entry.id
      await channelFinanceApi.updateEntry(targetId, {
        occurred_on: form.occurred_on,
        reason: finalReason,
        handler_name: form.handler_name.trim(),
      })
      for (const vid of removedIds.value) {
        await channelFinanceApi.deleteVoucher(vid)
      }
    }

    for (const item of pendingItems.value) {
      await channelFinanceApi.uploadVoucher(targetId, item.file)
    }

    ElMessage.success(props.mode === 'create' ? '已登记' : '已保存修改')
    emit('saved')
    emit('update:modelValue', false)
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.preset-select-row {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
}

.preset-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.locked-banner {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  margin-bottom: 16px;
  border-radius: 8px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.locked-amount {
  margin-left: 8px;
  font-size: 16px;
}

.voucher-box {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.voucher-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.hidden-input {
  display: none;
}

.thumb-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(76px, 1fr));
  gap: 8px;
}

.thumb-card {
  position: relative;
  width: 100%;
  aspect-ratio: 1;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
}

.thumb-card img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  cursor: pointer;
  display: block;
}

.thumb-loading {
  width: 100%;
  height: 100%;
  display: grid;
  place-items: center;
  font-size: 11px;
  color: var(--app-text-muted);
}

.pending-badge {
  position: absolute;
  left: 4px;
  bottom: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.65);
  color: #fff;
  font-size: 10px;
}

.thumb-remove {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 50%;
  background: rgba(0, 0, 0, 0.68);
  color: #fff;
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  display: grid;
  place-items: center;
}

.thumb-remove:hover {
  background: var(--el-color-danger);
}
</style>
