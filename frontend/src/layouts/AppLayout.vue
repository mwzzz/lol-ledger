<template>
  <div class="pos-shell">
    <SideRail />
    <div class="pos-body">
      <PosHeader />
      <main class="pos-main" :class="{ 'has-fab-dock': !auth.isSuperadmin && !fabDockHidden }">
        <router-view />
      </main>
    </div>
    <BottomNav />

    <!-- 桌面端右下角悬浮快捷操作（开一局 / 一键清包） -->
    <div
      v-if="!auth.isSuperadmin && !fabDockHidden"
      class="fab-dock desktop-only"
      role="group"
      aria-label="快捷操作"
    >
      <button
        type="button"
        class="fab-btn fab-open"
        @click="app.openSessionDialog()"
      >
        <el-icon class="fab-icon"><VideoPlay /></el-icon>
        <span>开一局</span>
      </button>
      <button
        v-if="app.settleModeEnabled"
        type="button"
        class="fab-btn"
        :class="app.settleSkipTea ? 'fab-settle-warn' : 'fab-settle'"
        :title="
          app.settleSkipTea
            ? '战绩图 / 查战绩一键清包（当前为纯清包·不扣茶模式）'
            : '战绩图 / 查战绩一键清包'
        "
        @click="app.openMatchSettleDialog()"
      >
        <el-icon class="fab-icon"><MagicStick /></el-icon>
        <span>一键清包</span>
      </button>
      <button
        type="button"
        class="fab-close"
        title="暂时关闭（刷新页面或重新登录后恢复显示）"
        aria-label="关闭快捷操作悬浮栏"
        @click="fabDockHidden = true"
      >
        <el-icon><Close /></el-icon>
      </button>
    </div>

    <!-- 全局开一局弹窗 -->
    <NewSessionDialog
      v-if="!auth.isSuperadmin"
      v-model="app.sessionDialogVisible"
      @created="app.notifySessionCreated()"
    />

    <!-- 全局一键清包弹窗（战绩图 / 查战绩拉对局） -->
    <MatchSettleDialog
      v-if="!auth.isSuperadmin && app.settleModeEnabled"
      v-model="app.matchSettleVisible"
      :active-table-name="globalActiveTable?.name || ''"
      :skip-tea="app.settleSkipTea"
      :room-players="globalActiveTable?.players || []"
      @settled="onGlobalMatchSettled"
    />

    <!-- 全局更新日志抽屉 -->
    <el-drawer v-model="app.changelogVisible" title="更新日志" size="min(440px, 92vw)">
      <div class="changelog">
        <section
          v-for="entry in CHANGELOG"
          :key="`${entry.date}-${entry.version ?? ''}`"
          class="log-entry"
        >
          <div class="log-head">
            <span class="log-date">{{ entry.date }}</span>
            <span v-if="entry.version" class="log-version">{{ entry.version }}</span>
          </div>
          <div v-for="group in entry.groups" :key="group.title" class="log-group">
            <div class="log-group-title">{{ group.title }}</div>
            <ul class="log-list">
              <li v-for="item in group.items" :key="item">{{ item }}</li>
            </ul>
          </div>
        </section>
      </div>
    </el-drawer>

    <!-- 全局修改密码弹窗 -->
    <el-dialog
      v-model="app.passwordDialogVisible"
      title="修改密码"
      width="420px"
      :close-on-click-modal="false"
    >
      <el-form label-width="86px">
        <el-form-item label="原密码">
          <el-input v-model="pwd.old" type="password" show-password autocomplete="off" />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="pwd.next" type="password" show-password autocomplete="off" />
        </el-form-item>
        <el-form-item label="再输一次">
          <el-input
            v-model="pwd.confirm"
            type="password"
            show-password
            autocomplete="off"
            @keyup.enter="submitPassword"
          />
        </el-form-item>
        <div class="pwd-hint">至少 8 位，包含字母和数字。改完需要重新登录。</div>
      </el-form>
      <template #footer>
        <el-button @click="app.passwordDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="savingPwd" @click="submitPassword">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Close, MagicStick, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { authApi, workbenchApi } from '@/api'
import type { SessionRow, WorkbenchTable } from '@/api/types'
import NewSessionDialog from '@/components/batches/NewSessionDialog.vue'
import MatchSettleDialog from '@/components/workbench/MatchSettleDialog.vue'
import { CHANGELOG } from '@/data/changelog'
import BottomNav from '@/layouts/BottomNav.vue'
import PosHeader from '@/layouts/PosHeader.vue'
import SideRail from '@/layouts/SideRail.vue'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const app = useAppStore()
const auth = useAuthStore()

const savingPwd = ref(false)
const fabDockHidden = ref(false)
const pwd = reactive({ old: '', next: '', confirm: '' })
const globalActiveTable = ref<WorkbenchTable | null>(null)

async function loadGlobalActiveTable() {
  if (auth.isSuperadmin || !app.settleModeEnabled) {
    globalActiveTable.value = null
    return
  }
  try {
    const list = await workbenchApi.tables()
    if (!list.length) {
      globalActiveTable.value = null
      return
    }
    const key = `lol_settle_active_table_${auth.user?.username || 'default'}`
    let preferredId: number | null = null
    try {
      const raw = localStorage.getItem(key)
      const num = raw ? Number(raw) : NaN
      if (Number.isInteger(num) && num > 0) preferredId = num
    } catch {
      // ignore
    }
    globalActiveTable.value =
      (preferredId ? list.find((t) => t.id === preferredId) : null) || list[0]
  } catch {
    globalActiveTable.value = null
  }
}

async function onGlobalMatchSettled(_session: SessionRow, syncPlayerIds?: number[]) {
  const tbl = globalActiveTable.value
  const canSync =
    syncPlayerIds &&
    (app.settleSkipTea
      ? syncPlayerIds.length >= 2 && syncPlayerIds.length <= 10
      : syncPlayerIds.length === 10)
  if (canSync && tbl) {
    try {
      await workbenchApi.updateTable(tbl.id, { player_ids: syncPlayerIds })
    } catch {
      // 房间同步失败不影响已入账清包
    }
  }
  app.notifySettleTableChanged()
  app.notifySessionCreated()
}

watch(
  () => app.matchSettleVisible,
  (open) => {
    if (open) {
      app.loadSettleSkipTea()
      void loadGlobalActiveTable()
    }
  },
)

watch(
  () => app.passwordDialogVisible,
  (visible) => {
    if (visible) {
      pwd.old = ''
      pwd.next = ''
      pwd.confirm = ''
    }
  },
)

async function submitPassword() {
  if (pwd.next.length < 8) {
    ElMessage.warning('新密码至少 8 位')
    return
  }
  if (pwd.next !== pwd.confirm) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  savingPwd.value = true
  try {
    await authApi.changePassword(pwd.old, pwd.next)
    ElMessage.success('密码已修改，请重新登录')
    app.passwordDialogVisible = false
    auth.reset()
    router.replace({ name: 'login' })
  } finally {
    savingPwd.value = false
  }
}

function isEditableTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  return Boolean(el?.closest('input, textarea, select, [contenteditable="true"]'))
}

function onGlobalKeydown(event: KeyboardEvent) {
  if (auth.isSuperadmin) return
  if (document.querySelector('.el-overlay:not([style*="display: none"])')) return

  // Ctrl+K 或 非输入框下的 '/' 聚焦玩家搜索
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    if (route.name !== 'pos') {
      void router.push({ name: 'pos' }).then(() => app.requestFocusSearch())
    } else {
      app.requestFocusSearch()
    }
    return
  }

  const editable = isEditableTarget(event.target)

  if (editable) return

  if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey) {
    event.preventDefault()
    if (route.name !== 'pos') {
      void router.push({ name: 'pos' }).then(() => app.requestFocusSearch())
    } else {
      app.requestFocusSearch()
    }
  }
}

onMounted(() => {
  app.applyTheme()
  window.addEventListener('keydown', onGlobalKeydown)
  if (auth.isLoggedIn) {
    void auth.fetchMe().catch(() => {})
  }
  if (!auth.isSuperadmin) {
    app.loadSettleSkipTea()
    void app.refreshToday()
    void app.refreshMyShift()
  }
})

onUnmounted(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
})

watch(
  () => route.fullPath,
  () => {
    if (!auth.isSuperadmin) {
      void app.refreshToday()
    }
  },
)

watch(
  () => auth.user?.id,
  () => {
    fabDockHidden.value = false
    if (!auth.isSuperadmin && auth.user) {
      app.loadUserShortcuts()
      void app.refreshMyShift()
    }
  },
)
</script>

<style scoped>
.pos-shell {
  min-height: 100vh;
  display: flex;
  background: var(--app-bg-canvas);
}

.pos-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.pos-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

@media (min-width: 769px) {
  .pos-main.has-fab-dock {
    padding-bottom: 84px;
  }
}

.fab-dock {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 20;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 6px;
  border-radius: 16px;
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-panel-glass);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  box-shadow:
    0 12px 28px rgba(15, 23, 42, 0.14),
    0 2px 6px rgba(15, 23, 42, 0.06);
}

.fab-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  height: 44px;
  padding: 0 20px;
  border-radius: 12px;
  border: 1px solid transparent;
  font: inherit;
  font-size: 14.5px;
  font-weight: 700;
  letter-spacing: 0.2px;
  white-space: nowrap;
  cursor: pointer;
  transition: transform 0.14s ease, box-shadow 0.14s ease, filter 0.14s ease;
}

.fab-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 14px rgba(15, 23, 42, 0.16);
}

.fab-btn:active {
  transform: translateY(0);
}

.fab-icon {
  font-size: 17px;
  flex: none;
}

.fab-open {
  background: var(--app-primary);
  color: #fff;
}

.fab-open:hover {
  filter: brightness(1.06);
}

.fab-settle {
  background: var(--el-color-primary-light-9, #e6f4f1);
  border-color: var(--app-primary);
  color: var(--app-primary);
}

.fab-settle:hover {
  background: var(--el-color-primary-light-8, #cce9e4);
}

.fab-settle-warn {
  background: var(--el-color-warning, #e6a23c);
  color: #fff;
}

.fab-settle-warn:hover {
  filter: brightness(1.05);
}

.fab-close {
  position: absolute;
  top: -8px;
  right: -8px;
  width: 22px;
  height: 22px;
  padding: 0;
  border-radius: 999px;
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-panel);
  color: var(--app-text-muted);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  cursor: pointer;
  opacity: 0.78;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.14);
  transition: opacity 0.14s ease, color 0.14s ease, background 0.14s ease, transform 0.14s ease;
}

.fab-dock:hover .fab-close,
.fab-close:hover,
.fab-close:focus-visible {
  opacity: 1;
}

.fab-close:hover {
  color: #fff;
  background: var(--el-color-danger, #f56c6c);
  border-color: var(--el-color-danger, #f56c6c);
  transform: scale(1.06);
}

@media (max-width: 768px) {
  .fab-dock {
    display: none;
  }
}

.pwd-hint {
  margin-left: 86px;
  font-size: 12px;
  color: var(--app-text-muted);
  line-height: 1.6;
}

.changelog {
  padding-bottom: 8px;
}

.log-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.log-date {
  font-size: 15px;
  font-weight: 600;
}

.log-version {
  padding: 1px 8px;
  border: 1px solid var(--app-primary-ring);
  border-radius: 999px;
  background: var(--app-primary-soft);
  font-size: 11px;
  color: var(--app-primary);
}

.log-group {
  margin-bottom: 14px;
}

.log-group-title {
  margin-bottom: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-main);
}

.log-list {
  margin: 0;
  padding-left: 18px;
  color: var(--el-text-color-regular);
  font-size: 12.5px;
  line-height: 1.85;
}

.log-list li::marker {
  color: var(--app-primary);
}

@media (max-width: 768px) {
  .pos-main {
    padding-bottom: 64px;
  }
}
</style>
