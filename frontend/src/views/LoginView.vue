<template>
  <div class="login-wrap">
    <div class="theme-switch-pos">
      <ThemePicker placement="bottom-end" />
    </div>

    <div class="login-card">
      <div class="brand">
        <img :src="brandIcon" alt="LOL" class="brand-mark-img" />
        <div>
          <div class="brand-title">LOL 记录管理</div>
          <div class="brand-sub">快速收退押金 · 玩家库开局扣费 · 经营对账</div>
        </div>
      </div>

      <div v-if="merchantHintName" class="merchant-banner">
        <div class="merchant-banner-text">
          <span class="merchant-badge">{{ merchantHintPlatform ? '开发者入口' : '专属门店' }}</span>
          <span class="merchant-name">{{ merchantHintName }}</span>
          <span class="merchant-code">({{ merchantCode }})</span>
        </div>
        <button type="button" class="merchant-switch" @click="clearMerchantCode">切换门店</button>
      </div>

      <el-alert
        v-if="loginNotice"
        :title="loginNotice"
        type="warning"
        :closable="false"
        show-icon
        class="login-notice"
      />

      <el-form class="form" @submit.prevent="submit">
        <el-form-item v-if="showMerchantInput">
          <el-input
            ref="merchantInputRef"
            v-model="merchantCode"
            size="large"
            placeholder="门店编码（如 jg，超管填 platform）"
            autocomplete="organization"
            :prefix-icon="Shop"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-form-item>
          <el-input
            v-model="username"
            size="large"
            placeholder="用户名"
            autocomplete="username"
            :prefix-icon="User"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-form-item>
          <el-input
            v-model="password"
            size="large"
            type="password"
            placeholder="密码"
            show-password
            autocomplete="current-password"
            :prefix-icon="Lock"
            @keyup.enter="submit"
          />
        </el-form-item>
        <div class="remember-row">
          <el-checkbox v-model="remember">30 天免登录</el-checkbox>
          <button
            v-if="!showMerchantInput && !merchantHintName"
            type="button"
            class="merchant-switch"
            @click="revealMerchantInput"
          >
            填写门店编码
          </button>
          <span v-else class="remember-hint">常用设备勾选，活跃自动续期</span>
        </div>
        <el-button class="submit" type="primary" size="large" :loading="loading" @click="submit">
          登录进入
        </el-button>
      </el-form>

      <div class="foot">门店账号由店长分配，忘记密码请联系店长重置。</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { Lock, Shop, User } from '@element-plus/icons-vue'
import { ElMessage, type InputInstance } from 'element-plus'
import { nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { authApi } from '@/api'
import brandIcon from '@/assets/brand-icon.png'
import ThemePicker from '@/components/common/ThemePicker.vue'
import { useAuthStore } from '@/stores/auth'

const LAST_MERCHANT_CODE_KEY = 'lol_last_merchant_code'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const merchantCode = ref('')
const merchantHintName = ref('')
const merchantHintPlatform = ref(false)
const showMerchantInput = ref(false)
const loginNotice = ref('')
const merchantInputRef = ref<InputInstance | null>(null)

const username = ref('')
const password = ref('')
const remember = ref(false)
const loading = ref(false)

async function loadMerchantHint(rawCode: string, fromUrl: boolean) {
  const code = rawCode.trim().toLowerCase()
  if (!code) return
  try {
    const hint = await authApi.merchantHint(code)
    merchantCode.value = hint.code
    merchantHintName.value = hint.name
    merchantHintPlatform.value = Boolean(hint.is_platform)
    showMerchantInput.value = false
    loginNotice.value = ''
  } catch {
    if (fromUrl) {
      merchantCode.value = code
      merchantHintName.value = ''
      merchantHintPlatform.value = false
      showMerchantInput.value = true
      loginNotice.value = `未找到门店编码「${code}」，请核对链接或手动输入`
    } else {
      localStorage.removeItem(LAST_MERCHANT_CODE_KEY)
      merchantCode.value = ''
      merchantHintName.value = ''
      merchantHintPlatform.value = false
    }
  }
}

function clearMerchantCode() {
  localStorage.removeItem(LAST_MERCHANT_CODE_KEY)
  merchantCode.value = ''
  merchantHintName.value = ''
  merchantHintPlatform.value = false
  showMerchantInput.value = false
  loginNotice.value = ''
  if (route.query.m) {
    const nextQuery = { ...route.query }
    delete nextQuery.m
    router.replace({ query: nextQuery })
  }
}

async function revealMerchantInput() {
  showMerchantInput.value = true
  await nextTick()
  merchantInputRef.value?.focus()
}

onMounted(() => {
  const urlCode = typeof route.query.m === 'string' ? route.query.m.trim() : ''
  if (urlCode) {
    void loadMerchantHint(urlCode, true)
    return
  }
  const saved = localStorage.getItem(LAST_MERCHANT_CODE_KEY) || ''
  if (saved) {
    void loadMerchantHint(saved, false)
  }
})

async function submit() {
  if (!username.value.trim() || !password.value) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  const normalizedCode = merchantCode.value.trim().toLowerCase()
  loading.value = true
  loginNotice.value = ''
  try {
    await auth.login(
      username.value.trim(),
      password.value,
      remember.value,
      normalizedCode || undefined,
    )
    if (auth.isSuperadmin) {
      router.replace({ name: 'platform' })
      return
    }
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.replace(redirect)
  } catch (err: any) {
    const data = err?.response?.data
    const detail = typeof data?.detail === 'string' ? data.detail : ''
    if (data?.code === 'MERCHANT_REQUIRED') {
      showMerchantInput.value = true
      merchantHintName.value = ''
      loginNotice.value = detail || '该用户名在多家门店存在，请输入门店编码'
      await nextTick()
      merchantInputRef.value?.focus()
      return
    }
    ElMessage.error(detail || '登录失败，请检查网络或重试')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-wrap {
  position: relative;
  min-height: 100vh;
  display: grid;
  place-items: center;
  background:
    radial-gradient(960px 520px at 50% -12%, var(--app-primary-soft), transparent 62%),
    var(--app-bg-canvas);
  padding: 24px;
}

.theme-switch-pos {
  position: absolute;
  top: 20px;
  right: 24px;
}

.login-card {
  width: min(396px, 100%);
  padding: 34px 32px 26px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow), var(--app-panel-highlight);
}

.brand {
  display: flex;
  align-items: center;
  gap: 13px;
  margin-bottom: 28px;
}

.brand-mark-img {
  width: 44px;
  height: 44px;
  object-fit: contain;
  flex: none;
  display: block;
}

.brand-title {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.015em;
}

.brand-sub {
  margin-top: 3px;
  font-size: 12px;
  color: var(--app-text-muted);
}

.merchant-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 14px;
  padding: 8px 12px;
  background: var(--app-primary-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-md);
  font-size: 12.5px;
}

.merchant-banner-text {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.merchant-badge {
  flex: none;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--app-primary);
  color: var(--app-on-primary);
  font-size: 11px;
  font-weight: 600;
}

.merchant-name {
  font-weight: 650;
  color: var(--app-text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.merchant-code {
  flex: none;
  color: var(--app-text-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11.5px;
}

.merchant-switch {
  flex: none;
  padding: 0;
  border: none;
  background: none;
  color: var(--app-primary);
  font-size: 12px;
  cursor: pointer;
}

.merchant-switch:hover {
  text-decoration: underline;
}

.login-notice {
  margin-bottom: 14px;
}

.form :deep(.el-form-item) {
  margin-bottom: 16px;
}

.remember-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: -4px 0 14px;
}

.remember-row :deep(.el-checkbox) {
  height: auto;
}

.remember-hint {
  font-size: 12px;
  color: var(--app-text-muted);
}

.submit {
  width: 100%;
  margin-top: 4px;
  font-weight: 650;
}

.foot {
  margin-top: 20px;
  font-size: 12px;
  color: var(--app-text-muted);
  line-height: 1.6;
}
</style>
