<template>
  <el-dialog
    v-model="visible"
    :title="player ? `${player.game_id} · 玩家专属查询码` : '玩家专属查询码'"
    width="460px"
    :close-on-click-modal="false"
  >
    <div v-loading="loading" class="portal-cred-body">
      <el-alert
        v-if="cred && !cred.portal_enabled"
        type="warning"
        :closable="false"
        show-icon
        title="当前门店尚未开启玩家端"
        description="管理员可在「设置 → 基础设置」打开「玩家端开放」开关后，玩家即可通过下方链接或查询码登录。"
        class="warn-box"
      />

      <template v-if="cred">
        <div class="cred-block">
          <div class="cred-label">专属查询链接（发给玩家微信，点开即自动登录）</div>
          <div class="cred-row">
            <el-input :model-value="fullUrl" readonly />
            <el-button type="primary" @click="copyText(fullUrl, '已复制专属查询链接')">
              复制链接
            </el-button>
          </div>
        </div>

        <div class="cred-block">
          <div class="cred-label">备用口令（在登录页输入游戏 ID + 6 位查询码）</div>
          <div class="code-box">
            <div>
              <span class="muted small">游戏 ID：</span>
              <b>{{ cred.game_id }}</b>
            </div>
            <div>
              <span class="muted small">查询码：</span>
              <b class="code-val mono">{{ cred.portal_code }}</b>
            </div>
            <el-button
              size="small"
              @click="copyText(shareSnippet, '已复制查询口令')"
            >
              复制口令
            </el-button>
          </div>
        </div>

        <p class="muted small hint">
          一客一码，玩家只能查看本人的押金余额与流水。若链接不慎转发给他人，管理员可点左下角「重置查询码」让旧链接立即失效。
        </p>
      </template>
    </div>

    <template #footer>
      <div class="dialog-foot">
        <el-button
          v-if="auth.isAdmin && cred"
          type="danger"
          plain
          :loading="resetting"
          @click="handleReset"
        >
          重置查询码
        </el-button>
        <div class="spacer"></div>
        <el-button @click="visible = false">关闭</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, ref, watch } from 'vue'

import { playerWallApi } from '@/api'
import type { PlayerPortalCredential, PlayerRow } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { playerPortalLoginUrl, playerPortalTokenUrl } from '@/utils/playerDomain'

const props = defineProps<{
  modelValue: boolean
  player: PlayerRow | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
}>()

const auth = useAuthStore()
const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const loading = ref(false)
const resetting = ref(false)
const cred = ref<PlayerPortalCredential | null>(null)

const fullUrl = computed(() => {
  if (!cred.value) return ''
  return playerPortalTokenUrl(cred.value.portal_token)
})

const shareSnippet = computed(() => {
  if (!cred.value) return ''
  return `玩家自助查询：${fullUrl.value}\n（或打开 ${playerPortalLoginUrl()} 输入游戏ID：${cred.value.game_id}，查询码：${cred.value.portal_code}）`
})

async function fetchCred(reset = false) {
  if (!props.player) return
  if (reset) resetting.value = true
  else loading.value = true
  try {
    cred.value = await playerWallApi.portalCredential(props.player.id, reset)
    if (reset) ElMessage.success('已重置查询码，旧链接已失效')
  } finally {
    loading.value = false
    resetting.value = false
  }
}

async function handleReset() {
  if (!props.player) return
  try {
    await ElMessageBox.confirm(
      `确认重置「${props.player.game_id}」的查询码？重置后旧链接、旧查询码和已登录设备将立即失效。`,
      '重置查询码',
      { type: 'warning', confirmButtonText: '确认重置', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  await fetchCred(true)
}

async function copyText(text: string, okMsg: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(okMsg)
  } catch {
    ElMessage.warning('浏览器不支持自动复制，请手动全选复制')
  }
}

watch(
  () => [props.modelValue, props.player?.id],
  ([open]) => {
    if (open && props.player) {
      cred.value = null
      void fetchCred(false)
    }
  },
)
</script>

<style scoped>
.portal-cred-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 120px;
}

.warn-box {
  margin-bottom: 2px;
}

.cred-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cred-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-muted);
}

.cred-row {
  display: flex;
  gap: 8px;
}

.code-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
}

.code-val {
  font-size: 18px;
  letter-spacing: 2px;
  color: var(--el-color-primary);
}

.hint {
  margin: 0;
  line-height: 1.6;
}

.dialog-foot {
  display: flex;
  align-items: center;
  gap: 8px;
}

.spacer {
  flex: 1;
}
</style>
