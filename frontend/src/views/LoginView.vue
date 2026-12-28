<template>
  <div class="login-wrap">
    <div class="theme-switch-pos">
      <ThemePicker placement="bottom-end" />
    </div>

    <div class="login-card">
      <div class="brand">
        <div class="brand-emblem">
          <img :src="brandIcon" alt="LOL" class="brand-mark-img" />
        </div>
        <h1 class="brand-title">{{ heroTitle }}</h1>
        <p class="brand-sub">{{ heroSubtitle }}</p>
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
            class="link-muted"
            @click="revealMerchantInput"
          >
            填写门店编码
          </button>
          <span v-else class="remember-hint">常用设备勾选，自动续期</span>
        </div>
        <el-button class="submit" type="primary" size="large" :loading="loading" @click="submit">
          登录进入
        </el-button>
      </el-form>

      <div class="foot">
        <span>门店账号由店长分配，忘记密码请联系店长重置</span>
        <button
          v-if="merchantHintName && !lockedByUrl"
          type="button"
          class="foot-switch"
          @click="clearMerchantCode"
        >
          切换账号归属
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { Lock, Shop, User } from '@element-plus/icons-vue'
import { ElMessage, type InputInstance } from 'element-plus'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { authApi } from '@/api'
import brandIcon from '@/assets/brand-icon.png'
import ThemePicker from '@/components/common/ThemePicker.vue'
import { useAuthStore } from '@/stores/auth'

const LAST_MERCHANT_CODE_KEY = 'lol_last_merchant_code'
const DEFAULT_TITLE = 'LOL 记录管理'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const merchantCode = ref('')
const merchantHintName = ref('')
const merchantHintPlatform = ref(false)
const lockedByUrl = ref(false)
const showMerchantInput = ref(false)
const loginNotice = ref('')
const merchantInputRef = ref<InputInstance | null>(null)

const username = ref('')
const password = ref('')
const remember = ref(false)
const loading = ref(false)

const heroTitle = computed(() => merchantHintName.value || DEFAULT_TITLE)
const heroSubtitle = computed(() =>
  merchantHintPlatform.value
    ? '商家与门店账号管理'
    : '快速收退押金 · 玩家库开局扣费 · 经营对账',
)

async function loadMerchantHint(rawCode: string, fromUrl: boolean) {
  const code = rawCode.trim().toLowerCase()
  if (!code) return
  try {
    const hint = await authApi.merchantHint(code)
    merchantCode.value = hint.code
    merchantHintName.value = hint.name
    merchantHintPlatform.value = Boolean(hint.is_platform)
    lockedByUrl.value = fromUrl
    showMerchantInput.value = false
    loginNotice.value = ''
    document.title = `${hint.name} · 登录`
  } catch {
    if (fromUrl) {
      merchantCode.value = code
      merchantHintName.value = ''
      merchantHintPlatform.value = false
      lockedByUrl.value = false
      showMerchantInput.value = true
      loginNotice.value = `未找到门店编码「${code}」，请核对链接或手动输入`
    } else {
      localStorage.removeItem(LAST_MERCHANT_CODE_KEY)
      merchantCode.value = ''
      merchantHintName.value = ''
      merchantHintPlatform.value = false
      lockedByUrl.value = false
    }
  }
}

function clearMerchantCode() {
  localStorage.removeItem(LAST_MERCHANT_CODE_KEY)
  merchantCode.value = ''
  merchantHintName.value = ''
  merchantHintPlatform.value = false
  lockedByUrl.value = false
  showMerchantInput.value = false
  loginNotice.value = ''
  document.title = DEFAULT_TITLE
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

onBeforeUnmount(() => {
  document.title = DEFAULT_TITLE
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
      lockedByUrl.value = false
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
    radial-gradient(880px 460px at 50% -10%, var(--app-primary-soft), transparent 64%),
    radial-gradient(620px 360px at 85% 100%, var(--app-primary-soft), transparent 72%),
    var(--app-bg-canvas);
  padding: 24px;
}

.theme-switch-pos {
  position: absolute;
  top: 20px;
  right: 24px;
}

.login-card {
  width: min(408px, 100%);
  padding: 40px 36px 28px;
  background: var(--app-bg-panel);
  border: 1px solid var(--app-border);
  border-radius: 18px;
  box-shadow: var(--app-shadow), var(--app-panel-highlight);
}

.brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding-bottom: 24px;
  margin-bottom: 26px;
  border-bottom: 1px solid var(--app-border);
}

.brand-emblem {
  width: 60px;
  height: 60px;
  display: grid;
  place-items: center;
  border-radius: 16px;
  background: var(--app-primary-soft);
  border: 1px solid var(--app-border);
  box-shadow: var(--app-panel-highlight), 0 6px 20px var(--app-primary-soft);
  margin-bottom: 16px;
}

.brand-mark-img {
  width: 40px;
  height: 40px;
  object-fit: contain;
  display: block;
}

.brand-title {
  margin: 0;
  font-size: 23px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.25;
  color: var(--app-text-main);
}

.brand-sub {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--app-text-muted);
  letter-spacing: 0.01em;
}

.login-notice {
  margin-bottom: 16px;
  border-radius: 10px;
}

.form :deep(.el-form-item) {
  margin-bottom: 16px;
}

.form :deep(.el-input__wrapper) {
  min-height: 44px;
  padding: 0 13px;
  border-radius: 10px;
  background: var(--app-bg-subtle);
  box-shadow: 0 0 0 1px var(--app-border) inset;
  transition: box-shadow 0.16s ease, background-color 0.16s ease;
}

.form :deep(.el-input__wrapper.is-focus) {
  background: var(--app-bg-panel);
  box-shadow: 0 0 0 1.5px var(--app-primary) inset, 0 0 0 4px var(--app-primary-ring);
}

.form :deep(.el-input__inner) {
  color: var(--app-text-main);
}

/* 兼容浏览器自动填充，消除刺眼的蓝色底块 */
.form :deep(.el-input__inner:-webkit-autofill),
.form :deep(.el-input__inner:-webkit-autofill:hover),
.form :deep(.el-input__inner:-webkit-autofill:focus) {
  -webkit-box-shadow: 0 0 0 100px var(--app-bg-subtle) inset;
  -webkit-text-fill-color: var(--app-text-main);
  caret-color: var(--app-text-main);
  border-radius: 6px;
  transition: background-color 9999s ease-out 0s;
}

.remember-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: -2px 0 18px;
}

.remember-row :deep(.el-checkbox) {
  height: auto;
}

.remember-hint {
  font-size: 12px;
  color: var(--app-text-muted);
}

.link-muted {
  padding: 0;
  border: none;
  background: none;
  color: var(--app-primary);
  font-size: 12px;
  cursor: pointer;
}

.link-muted:hover {
  text-decoration: underline;
}

.submit {
  width: 100%;
  height: 44px;
  border-radius: 10px;
  font-size: 14.5px;
  font-weight: 650;
  letter-spacing: 0.04em;
  transition: transform 0.14s ease, box-shadow 0.14s ease;
}

.submit:not(:disabled):hover {
  transform: translateY(-1px);
  box-shadow: 0 8px 20px var(--app-primary-soft);
}

.foot {
  margin-top: 22px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  text-align: center;
  font-size: 12px;
  color: var(--app-text-muted);
  line-height: 1.5;
}

.foot-switch {
  padding: 0;
  border: none;
  background: none;
  color: var(--app-text-muted);
  font-size: 11.5px;
  text-decoration: underline;
  text-underline-offset: 2px;
  opacity: 0.8;
  cursor: pointer;
}

.foot-switch:hover {
  color: var(--app-primary);
  opacity: 1;
}

@media (max-width: 480px) {
  .login-card {
    padding: 34px 24px 24px;
    border-radius: 16px;
  }
}
</style>
