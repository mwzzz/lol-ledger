<template>
  <el-dialog
    :model-value="modelValue"
    title="快捷键设置"
    width="440px"
    :close-on-click-modal="false"
    @update:model-value="close"
  >
    <div class="shortcut-panel">
      <div class="shortcut-row primary">
        <div class="sr-info">
          <div class="sr-label">开一局</div>
          <div class="sr-desc">随时打开「新增场次」弹窗</div>
        </div>
        <button
          type="button"
          class="capture-box"
          :class="{ recording, empty: !draft }"
          @click="startRecording"
        >
          <kbd v-if="draft" class="cap-kbd">{{ draft }}</kbd>
          <span v-else class="cap-empty">未设置</span>
          <span class="cap-state">{{ recording ? '请按按键…' : '点击修改' }}</span>
        </button>
      </div>

      <div v-if="errorMsg" class="shortcut-error">{{ errorMsg }}</div>
      <div v-else-if="recording" class="shortcut-recording">
        正在等待按键输入（支持单键或 Ctrl / Alt 组合键，按 Esc 取消录入）
      </div>

      <div class="shortcut-quick-actions">
        <el-button size="small" @click="restoreDefault">
          恢复默认（{{ DEFAULT_OPEN_SESSION_SHORTCUT }}）
        </el-button>
        <el-button size="small" :disabled="!draft" @click="clearShortcut">停用</el-button>
      </div>

      <div class="shortcut-divider"></div>

      <div class="shortcut-row readonly">
        <div class="sr-info">
          <div class="sr-label">搜玩家</div>
          <div class="sr-desc">固定快捷键，暂不支持修改</div>
        </div>
        <div class="fixed-keys">
          <kbd class="pos-kbd">/</kbd>
          <span class="muted small">或</span>
          <kbd class="pos-kbd">Ctrl+K</kbd>
        </div>
      </div>

      <div class="shortcut-tip">
        仅保存在当前浏览器与当前登录账号下，不影响其他店员；打字输入时单键不会误触发，打开弹窗时所有快捷键自动暂停。
      </div>
    </div>

    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button type="primary" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onUnmounted, ref, watch } from 'vue'

import { useAppStore } from '@/stores/app'
import { captureShortcut, DEFAULT_OPEN_SESSION_SHORTCUT } from '@/utils/shortcuts'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ (event: 'update:modelValue', value: boolean): void }>()

const app = useAppStore()

const draft = ref(app.openSessionShortcut)
const recording = ref(false)
const errorMsg = ref('')

function startRecording() {
  recording.value = true
  errorMsg.value = ''
}

function restoreDefault() {
  draft.value = DEFAULT_OPEN_SESSION_SHORTCUT
  recording.value = false
  errorMsg.value = ''
}

function clearShortcut() {
  draft.value = ''
  recording.value = false
  errorMsg.value = ''
}

function onKeydown(event: KeyboardEvent) {
  if (!props.modelValue || !recording.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    recording.value = false
    errorMsg.value = ''
    return
  }

  const res = captureShortcut(event)
  if (res.ok && res.value) {
    event.preventDefault()
    event.stopPropagation()
    draft.value = res.value
    errorMsg.value = ''
    recording.value = false
    return
  }
  if (res.ignore) return
  event.preventDefault()
  event.stopPropagation()
  errorMsg.value = res.reason || '不支持该按键'
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible) {
      draft.value = app.openSessionShortcut
      errorMsg.value = ''
      recording.value = true
      window.addEventListener('keydown', onKeydown, true)
    } else {
      recording.value = false
      window.removeEventListener('keydown', onKeydown, true)
    }
  },
)

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown, true)
})

function close() {
  recording.value = false
  emit('update:modelValue', false)
}

function save() {
  if (!app.setOpenSessionShortcut(draft.value)) {
    errorMsg.value = '快捷键无效，请重新录入'
    return
  }
  ElMessage.success(
    draft.value ? `「开一局」快捷键已设为 ${draft.value}` : '已停用「开一局」快捷键',
  )
  close()
}
</script>

<style scoped>
.shortcut-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.shortcut-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: var(--app-radius-sm);
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
}

.shortcut-row.readonly {
  opacity: 0.85;
}

.sr-info {
  min-width: 0;
}

.sr-label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--app-text-main);
}

.sr-desc {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--app-text-muted);
}

.capture-box {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-panel);
  color: var(--app-text-main);
  font: inherit;
  cursor: pointer;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
  flex: none;
}

.capture-box:hover {
  border-color: var(--app-primary);
}

.capture-box.recording {
  border-color: var(--app-primary);
  box-shadow: 0 0 0 3px var(--app-primary-soft);
}

.cap-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 22px;
  padding: 0 7px;
  border-radius: 5px;
  border: 1px solid var(--app-primary-ring);
  background: var(--app-primary-soft);
  color: var(--app-primary);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
}

.cap-empty {
  font-size: 12px;
  color: var(--app-text-muted);
}

.cap-state {
  font-size: 11.5px;
  color: var(--app-text-muted);
  white-space: nowrap;
}

.capture-box.recording .cap-state {
  color: var(--app-primary);
  font-weight: 600;
}

.shortcut-error {
  font-size: 12px;
  color: var(--el-color-danger);
  line-height: 1.5;
}

.shortcut-recording {
  font-size: 12px;
  color: var(--app-primary);
  line-height: 1.5;
}

.shortcut-quick-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.shortcut-divider {
  height: 1px;
  margin: 2px 0;
  background: var(--app-border);
}

.fixed-keys {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.small {
  font-size: 11.5px;
}

.shortcut-tip {
  margin-top: 2px;
  padding: 9px 11px;
  border-radius: 8px;
  border: 1px dashed var(--app-border-strong);
  background: var(--app-bg-panel);
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--app-text-muted);
}
</style>
