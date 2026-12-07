<template>
  <el-dialog
    :model-value="modelValue"
    :title="player ? '编辑玩家' : '新增玩家'"
    width="440px"
    :close-on-click-modal="false"
    @update:model-value="close"
  >
    <el-form label-width="118px">
      <el-form-item label="游戏名" required>
        <el-input v-model="form.game_id" placeholder="游戏 id 或召唤师名" maxlength="64" />
      </el-form-item>
      <el-form-item label="段位（常玩位置）">
        <el-input
          v-model="form.account"
          placeholder="可选，如 钻石II / 中单、打野"
          maxlength="64"
        />
      </el-form-item>
      <el-form-item label="备注">
        <el-input
          v-model="form.remark"
          type="textarea"
          :rows="3"
          maxlength="200"
          show-word-limit
          placeholder="可选，比如常来的时间段"
        />
      </el-form-item>
      <el-form-item label="黑名单">
        <el-switch v-model="form.is_blacklisted" active-text="禁止开游戏" />
      </el-form-item>
      <el-form-item v-if="auth.isAdmin" label="专属茶水(元/局)">
        <el-input
          v-model="form.custom_tea_yuan"
          placeholder="留空跟随本局默认，可填 0"
          clearable
        />
        <div class="tea-hint">仅管理员可设置；设置后开局固定按该金额扣茶水（0 表示记局数但不扣茶水）。</div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref, watch } from 'vue'

import { playerApi } from '@/api'
import type { PlayerRow } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { formatCents, parseYuan } from '@/utils/money'

const auth = useAuthStore()

const props = defineProps<{
  modelValue: boolean
  player: PlayerRow | null
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'saved', value: PlayerRow): void
}>()

const form = reactive({
  game_id: '',
  account: '',
  remark: '',
  is_blacklisted: false,
  custom_tea_yuan: '',
})
const saving = ref(false)

watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) return
    form.game_id = props.player?.game_id || ''
    form.account = props.player?.account || ''
    form.remark = props.player?.remark || ''
    form.is_blacklisted = props.player?.is_blacklisted || false
    form.custom_tea_yuan =
      props.player?.custom_tea_cents !== null && props.player?.custom_tea_cents !== undefined
        ? formatCents(props.player.custom_tea_cents)
        : ''
  },
)

function close() {
  emit('update:modelValue', false)
}

async function submit() {
  if (!form.game_id.trim()) {
    ElMessage.warning('请填写游戏名')
    return
  }
  let customTeaCents: number | null = null
  if (auth.isAdmin) {
    const rawTea = form.custom_tea_yuan.trim()
    if (rawTea !== '') {
      const parsed = parseYuan(rawTea)
      if (parsed === null || parsed > 1_000_000) {
        ElMessage.warning('专属茶水请填大于等于 0 的有效金额（最多两位小数）')
        return
      }
      customTeaCents = parsed
    }
  }
  saving.value = true
  try {
    const payload: Record<string, unknown> = {
      game_id: form.game_id.trim(),
      account: form.account.trim(),
      remark: form.remark.trim(),
      is_blacklisted: form.is_blacklisted,
    }
    if (auth.isAdmin) {
      payload.custom_tea_cents = customTeaCents
    }
    const row = props.player
      ? await playerApi.update(props.player.id, payload)
      : await playerApi.create(payload)
    ElMessage.success(props.player ? '已保存' : '已新增')
    emit('saved', row)
    close()
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.tea-hint {
  margin-top: 4px;
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--app-text-muted);
}
</style>
