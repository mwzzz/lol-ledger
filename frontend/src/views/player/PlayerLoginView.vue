<template>
  <div class="portal-login-page">
    <div class="login-card">
      <div class="brand-row">
        <div class="brand-badge">L</div>
        <div>
          <h1 class="brand-title">玩家自助查询</h1>
          <p class="brand-sub">查看个人押金余额、流水与本店玩家墙</p>
        </div>
      </div>

      <div v-if="autoLogging" class="auto-box">
        <el-icon class="is-loading"><Loading /></el-icon>
        <span>正在通过专属链接自动登录…</span>
      </div>

      <el-alert
        v-if="errorMsg"
        :title="errorMsg"
        type="error"
        :closable="false"
        show-icon
        class="err-box"
      />

      <el-form
        v-if="!autoLogging"
        label-position="top"
        class="login-form"
        @submit.prevent="submitCode"
      >
        <el-form-item label="游戏 ID">
          <el-input
            v-model="gameId"
            size="large"
            placeholder="请输入你在店里登记的游戏 ID"
            clearable
            autocomplete="off"
          />
        </el-form-item>
        <el-form-item label="6 位查询码">
          <el-input
            v-model="code"
            size="large"
            maxlength="16"
            placeholder="向店员获取的 6 位查询码"
            clearable
            autocomplete="off"
            @keyup.enter="submitCode"
          />
        </el-form-item>
        <el-button
          type="primary"
          size="large"
          class="submit-btn"
          :loading="playerAuth.loading"
          @click="submitCode"
        >
          进入我的账单
        </el-button>
      </el-form>

      <div class="hint-box">
        <div>如何获取查询码或专属链接？</div>
        <p>联系本店店员或管理员，在玩家库一键复制你的专属查询链接（点开即登）或 6 位查询码即可。一客一码，仅可查看本人账单。</p>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { Loading } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { playerErrorMessage } from '@/api/playerPortal'
import { usePlayerAuthStore } from '@/stores/playerAuth'
import { isPlayerPortalHost, PLAYER_HOST_PATH } from '@/utils/playerDomain'

const route = useRoute()
const router = useRouter()
const playerAuth = usePlayerAuthStore()

const gameId = ref('')
const code = ref('')
const errorMsg = ref('')
const autoLogging = ref(false)

async function submitCode() {
  errorMsg.value = ''
  const gid = gameId.value.trim()
  const c = code.value.trim()
  if (!gid || !c) {
    errorMsg.value = '请填写游戏 ID 和查询码'
    return
  }
  try {
    await playerAuth.loginByCode(gid, c)
    ElMessage.success('登录成功')
    if (!isPlayerPortalHost()) {
      await router.replace({ name: 'player-portal' })
    }
  } catch (err) {
    errorMsg.value = playerErrorMessage(err)
  }
}

onMounted(async () => {
  const token = typeof route.query.t === 'string' ? route.query.t.trim() : ''
  if (token) {
    autoLogging.value = true
    errorMsg.value = ''
    try {
      await playerAuth.loginByToken(token)
      await router.replace(isPlayerPortalHost() ? PLAYER_HOST_PATH : { name: 'player-portal' })
      return
    } catch (err) {
      errorMsg.value = playerErrorMessage(err)
    } finally {
      autoLogging.value = false
    }
  } else if (playerAuth.isLoggedIn && !isPlayerPortalHost()) {
    await router.replace({ name: 'player-portal' })
  }
})
</script>

<style scoped>
.portal-login-page {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 20px 16px;
  background: linear-gradient(160deg, #f3f7f6 0%, #e7f1ef 100%);
}

.login-card {
  width: 100%;
  max-width: 400px;
  background: #ffffff;
  border: 1px solid #d9e6e3;
  border-radius: 16px;
  padding: 26px 22px 22px;
  box-shadow: 0 12px 32px rgba(15, 86, 79, 0.08);
}

.brand-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}

.brand-badge {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: linear-gradient(135deg, #0f766e, #115e59);
  color: #ffffff;
  font-size: 20px;
  font-weight: 800;
  display: grid;
  place-items: center;
  flex: none;
}

.brand-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  color: #13312e;
}

.brand-sub {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: #607874;
}

.auto-box {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 28px 0;
  color: #0f766e;
  font-size: 14px;
}

.err-box {
  margin-bottom: 14px;
}

.submit-btn {
  width: 100%;
  margin-top: 4px;
  font-weight: 600;
}

.hint-box {
  margin-top: 18px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f5f9f8;
  border: 1px solid #e2eeeb;
  font-size: 12px;
  color: #546e6a;
  line-height: 1.6;
}

.hint-box > div {
  font-weight: 600;
  color: #264844;
  margin-bottom: 4px;
}

.hint-box p {
  margin: 0;
}
</style>
