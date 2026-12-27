<template>
  <header class="pos-header">
    <div class="ph-left">
      <button
        type="button"
        class="mobile-brand mobile-only"
        @click="router.push(auth.isSuperadmin ? '/platform' : '/')"
      >
        <img :src="brandIcon" alt="LOL" class="mobile-brand-icon" />
      </button>

      <span v-if="auth.isSuperadmin" class="shop-pill dev">开发者平台</span>
      <span v-else class="shop-pill">{{ auth.merchantName || '本店玩家库' }}</span>
      <a
        v-if="!auth.isSuperadmin && app.websiteUrl"
        :href="app.websiteUrl"
        target="_blank"
        rel="noopener noreferrer"
        class="site-link-pill desktop-only"
        :title="`打开门店官网：${app.websiteUrl}`"
      >
        官网 ↗
      </a>
      <a
        v-if="!auth.isSuperadmin"
        href="https://cc.mwdec25.cn/"
        target="_blank"
        rel="noopener noreferrer"
        class="site-link-pill desktop-only"
        title="打开 LOL 自定义战绩助手：https://cc.mwdec25.cn/"
      >
        LOL助手 ↗
      </a>

      <template v-if="!auth.isSuperadmin">
        <span class="ph-divider desktop-only"></span>
        <div class="today-brief">
          <span class="live-dot"></span>
          <template v-if="app.todayError">
            <span class="err-text">今日数据不可用</span>
            <el-button link type="primary" size="small" @click="app.refreshToday()">重试</el-button>
          </template>
          <template v-else-if="app.todayLoading && !app.today">
            <span class="muted">同步中…</span>
          </template>
          <template v-else-if="app.today">
            <span class="muted">今日</span>
            <b>{{ app.today.session_count }} 局</b>
            <span class="dot-sep">·</span>
            <span>茶水 <b class="val-in">¥{{ formatCents(app.today.tea_cents) }}</b></span>
            <span class="dot-sep desktop-only">·</span>
            <span class="muted desktop-only">
              收 ¥{{ formatCents(app.today.add_deposit_cents) }} / 退 ¥{{ formatCents(app.today.refund_cents) }}
            </span>
          </template>
          <template v-else>
            <span class="muted">今日暂未开局</span>
          </template>
        </div>
      </template>
    </div>

    <div class="ph-right">
      <div v-if="!auth.isSuperadmin" class="shortcut-hints desktop-only">
        <button
          type="button"
          class="hint-chip"
          :class="{ 'is-active': isQuickRecordsActive('normal_sessions') }"
          title="直达账本：查看我的茶水场次"
          @click="openMyRecords('normal_sessions')"
        >
          <span>我的茶水场次</span>
        </button>
        <button
          type="button"
          class="hint-chip"
          :class="{ 'is-active': isQuickRecordsActive('settle_sessions') }"
          title="直达账本：查看我的清包场次"
          @click="openMyRecords('settle_sessions')"
        >
          <span>我的清包场次</span>
        </button>
        <button type="button" class="hint-chip" @click="triggerSearch">
          <kbd class="pos-kbd">/</kbd>
          <span>搜玩家</span>
        </button>
      </div>

      <el-button
        v-if="!auth.isSuperadmin"
        type="primary"
        size="small"
        :icon="VideoPlay"
        class="open-session-btn"
        @click="app.openSessionDialog()"
      >
        <span>开一局</span>
      </el-button>

      <el-button
        v-if="!auth.isSuperadmin && app.settleModeEnabled"
        :type="app.settleSkipTea ? 'warning' : 'primary'"
        :plain="!app.settleSkipTea"
        size="small"
        :icon="MagicStick"
        class="open-session-btn"
        :title="
          app.settleSkipTea
            ? '战绩图 / 查战绩一键清包（当前为纯清包·不扣茶模式）'
            : '战绩图 / 查战绩一键清包'
        "
        @click="app.openMatchSettleDialog()"
      >
        <span>一键清包</span>
      </el-button>

      <div v-if="!auth.isSuperadmin" class="shift-zone">
        <template v-if="!app.clockedIn">
          <el-tooltip content="打卡后实时统计你本班的场次、茶水、差额与分红" placement="bottom">
            <button type="button" class="clock-btn" @click="onClockIn">
              <el-icon><AlarmClock /></el-icon>
              <span>上班打卡</span>
            </button>
          </el-tooltip>
        </template>
        <template v-else>
          <el-tooltip placement="bottom-end">
            <template #content>
              <div class="shift-tip">
                <div>本班开始：{{ app.shiftStartText ? formatClock(app.shiftStartText) : '--' }}</div>
                <div>
                  人次 {{ app.myShift?.player_times ?? 0 }} · 收押金 ¥{{ formatCents(app.myShift?.add_deposit_cents ?? 0) }} ·
                  退押金 ¥{{ formatCents(app.myShift?.refund_cents ?? 0) }}
                </div>
                <div v-if="app.shiftStale" class="tip-warn">
                  打卡已超过 24 小时，仅统计最近 24 小时，建议重新打卡
                </div>
              </div>
            </template>
            <div class="my-shift-pill">
              <span class="ms-title">
                本班
                <span class="muted">{{ app.shiftStartText ? formatClock(app.shiftStartText) : '--' }}</span>
              </span>
              <span v-if="app.shiftStale" class="stale-badge">!</span>
              <span><b>{{ app.myShift?.session_count ?? 0 }}</b> 局</span>
              <span class="dot-sep">·</span>
              <span>茶水 <b>¥{{ formatCents(app.myShift?.tea_cents ?? 0) }}</b></span>
              <span class="dot-sep">·</span>
              <span>
                差额
                <b :class="(app.myShift?.cash_diff_cents ?? 0) < 0 ? 'val-out' : 'val-in'">
                  ¥{{ formatCents(app.myShift?.cash_diff_cents ?? 0) }}
                </b>
              </span>
              <span class="dot-sep desktop-only">·</span>
              <span class="desktop-only">
                分红 <b class="val-div">¥{{ formatCents(app.myShift?.dividend_cents ?? 0) }}</b>
              </span>
            </div>
          </el-tooltip>
          <button type="button" class="mini-action" @click="onClockIn">重打</button>
          <button
            type="button"
            class="mini-action icon"
            title="刷新本班数据"
            @click="app.refreshMyShift()"
          >
            <el-icon :class="{ 'is-loading': app.myShiftLoading }"><Refresh /></el-icon>
          </button>
        </template>
      </div>

      <!-- 移动端账号菜单（桌面端在左侧 SideRail 底部） -->
      <el-dropdown
        trigger="click"
        class="mobile-user mobile-only"
        @command="onMobileCommand"
        @visible-change="(v: boolean) => v && app.markThemeAnnouncementSeen()"
      >
        <button type="button" class="m-avatar">
          {{ (auth.displayName || '用').slice(0, 1) }}
          <span v-if="app.hasUnreadTheme" class="m-unread-dot" aria-hidden="true"></span>
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item v-if="!auth.isSuperadmin && app.websiteUrl" command="website">
              访问官网 ↗
            </el-dropdown-item>
            <el-dropdown-item v-if="!auth.isSuperadmin" command="lol-helper">
              LOL助手 ↗
            </el-dropdown-item>
            <el-dropdown-item v-if="!auth.isSuperadmin" command="settings">店铺设置</el-dropdown-item>
            <el-dropdown-item command="changelog">更新日志</el-dropdown-item>
            <el-dropdown-item
              v-for="(item, idx) in THEMES"
              :key="item.id"
              :command="`theme:${item.id}`"
              :divided="idx === 0"
            >
              <span class="m-theme-item">
                <span
                  class="m-theme-swatch"
                  :style="{
                    background: `linear-gradient(135deg, ${item.swatchBg} 50%, ${item.swatchAccent} 50%)`,
                  }"
                ></span>
                <span>{{ item.label }}</span>
                <span v-if="item.isNew" class="m-theme-new">NEW</span>
                <span v-if="app.theme === item.id" class="m-theme-active">✓</span>
              </span>
            </el-dropdown-item>
            <el-dropdown-item command="password" divided>修改密码</el-dropdown-item>
            <el-dropdown-item command="logout">退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
</template>

<script setup lang="ts">
import { AlarmClock, MagicStick, Refresh, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import brandIcon from '@/assets/brand-icon.png'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'
import { formatClock } from '@/utils/datetime'
import { formatCents } from '@/utils/money'
import { THEMES, type ThemeId } from '@/utils/themes'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const app = useAppStore()

function onClockIn() {
  app.clockIn()
  ElMessage.success('已更新本班打卡时间')
}

function openMyRecords(sub: 'normal_sessions' | 'settle_sessions') {
  const uid = auth.user?.id
  void router.push({
    name: 'reports',
    query: {
      tab: 'records',
      sub,
      ...(uid ? { operator_id: String(uid) } : {}),
    },
  })
}

function isQuickRecordsActive(sub: 'normal_sessions' | 'settle_sessions'): boolean {
  if (route.name !== 'reports') return false
  const tab = typeof route.query.tab === 'string' ? route.query.tab : 'records'
  if (tab !== 'records') return false
  const uid = auth.user?.id ? String(auth.user.id) : ''
  return route.query.sub === sub && Boolean(uid) && route.query.operator_id === uid
}

function triggerSearch() {
  if (route.name !== 'pos') {
    void router.push({ name: 'pos' }).then(() => app.requestFocusSearch())
  } else {
    app.requestFocusSearch()
  }
}

async function onMobileCommand(cmd: string) {
  if (cmd === 'website') {
    if (app.websiteUrl) window.open(app.websiteUrl, '_blank', 'noopener,noreferrer')
  } else if (cmd === 'lol-helper') {
    window.open('https://cc.mwdec25.cn/', '_blank', 'noopener,noreferrer')
  } else if (cmd === 'settings') router.push({ name: 'settings' })
  else if (cmd.startsWith('theme:')) app.setTheme(cmd.slice(6) as ThemeId)
  else if (cmd === 'changelog') app.changelogVisible = true
  else if (cmd === 'password') app.passwordDialogVisible = true
  else if (cmd === 'logout') {
    await auth.logout()
    router.replace({ name: 'login' })
  }
}
</script>

<style scoped>
.pos-header {
  min-height: 42px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 18px;
  background: var(--app-bg-panel-glass);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-bottom: 1px solid var(--app-border);
  position: sticky;
  top: 0;
  z-index: 25;
  font-size: 12.5px;
}

.ph-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.mobile-brand {
  width: 28px;
  height: 28px;
  padding: 0;
  border: none;
  border-radius: 7px;
  background: transparent;
  display: inline-grid;
  place-items: center;
  cursor: pointer;
}

.mobile-brand-icon {
  width: 26px;
  height: 26px;
  object-fit: contain;
  display: block;
}

.shop-pill {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border-radius: 6px;
  background: var(--app-primary-soft);
  color: var(--app-primary);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.shop-pill.dev {
  background: var(--app-warning-soft);
  color: var(--el-color-warning);
}

.site-link-pill {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-subtle);
  color: var(--app-text-main);
  font-size: 11.5px;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  transition: border-color 0.14s ease, color 0.14s ease, background-color 0.14s ease;
}

.site-link-pill:hover {
  border-color: var(--app-primary);
  color: var(--app-primary);
  background: var(--app-primary-soft);
}

.ph-divider {
  width: 1px;
  height: 14px;
  background: var(--app-border-strong);
}

.today-brief {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  white-space: nowrap;
}

.today-brief b,
.my-shift-pill b {
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--el-color-success);
  box-shadow: 0 0 0 3px var(--app-success-soft);
  flex: none;
}

.dot-sep {
  color: var(--app-border-strong);
}

.val-in {
  color: var(--el-color-success);
}

.val-out,
.err-text {
  color: var(--el-color-danger);
}

.val-div {
  color: var(--app-primary);
}

.ph-right {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
  flex: none;
}

.shortcut-hints {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.hint-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 8px;
  border-radius: 7px;
  border: 1px solid var(--app-border);
  background: var(--app-bg-subtle);
  color: var(--app-text-muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.14s ease, color 0.14s ease;
}

.hint-chip:hover {
  border-color: var(--app-border-strong);
  color: var(--app-text-main);
}

.hint-chip.is-active {
  border-color: var(--app-primary);
  color: var(--app-primary);
  background: var(--app-primary-soft, rgba(15, 118, 110, 0.08));
}

.open-session-btn {
  height: 26px;
  padding: 0 10px;
  border-radius: 7px;
  font-weight: 600;
  flex: none;
}

.open-session-btn :deep(.el-icon + span) {
  margin-left: 4px;
}

.open-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 17px;
  height: 16px;
  margin-left: 6px;
  padding: 0 4px;
  border-radius: 4px;
  border: 1px solid rgba(255, 255, 255, 0.38);
  background: rgba(255, 255, 255, 0.16);
  color: inherit;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 10.5px;
  font-weight: 700;
  line-height: 1;
  cursor: pointer;
  transition: background 0.14s ease, border-color 0.14s ease;
}

.open-kbd:hover {
  background: rgba(255, 255, 255, 0.3);
  border-color: rgba(255, 255, 255, 0.65);
}

.shift-zone {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.clock-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 26px;
  padding: 0 10px;
  border-radius: 7px;
  border: 1px solid var(--app-primary-ring);
  background: var(--app-primary-soft);
  color: var(--app-primary);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.14s ease;
}

.clock-btn:hover {
  background: var(--app-bg-active);
}

.my-shift-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 10px;
  border-radius: 999px;
  background: var(--app-bg-subtle);
  border: 1px solid var(--app-border);
  font-size: 12px;
}

.ms-title {
  font-weight: 600;
  color: var(--app-text-main);
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.stale-badge {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--el-color-warning);
  color: #111;
  font-size: 10px;
  font-weight: 700;
  display: inline-grid;
  place-items: center;
}

.mini-action {
  height: 24px;
  padding: 0 6px;
  border: none;
  border-radius: 5px;
  background: transparent;
  color: var(--app-text-muted);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

.mini-action:hover {
  background: var(--app-bg-hover);
  color: var(--app-primary);
}

.mini-action.icon {
  display: inline-grid;
  place-items: center;
  width: 24px;
  padding: 0;
}

.shift-tip {
  font-size: 12px;
  line-height: 1.6;
}

.tip-warn {
  color: var(--el-color-warning);
  margin-top: 2px;
}

.m-avatar {
  position: relative;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  border: 1px solid var(--app-border-strong);
  background: var(--app-bg-subtle);
  color: var(--app-text-main);
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}

.m-theme-item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.m-theme-swatch {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 1px solid var(--app-border-strong);
  flex: none;
}

.m-theme-active {
  margin-left: auto;
  color: var(--app-primary);
  font-weight: 700;
}

.m-unread-dot {
  position: absolute;
  top: -2px;
  right: -2px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #ef4444;
  border: 1.5px solid var(--app-bg-panel);
  pointer-events: none;
}

.m-theme-new {
  display: inline-flex;
  align-items: center;
  height: 15px;
  padding: 0 5px;
  border-radius: 999px;
  background: #ef4444;
  color: #ffffff;
  font-size: 9px;
  font-weight: 700;
  line-height: 1;
}

@media (max-width: 768px) {
  .pos-header {
    padding: 6px 12px;
    flex-wrap: wrap;
    row-gap: 6px;
  }

  .ph-right {
    width: 100%;
    justify-content: space-between;
    margin-left: 0;
  }

  .shift-zone {
    flex: 1;
    min-width: 0;
  }

  .my-shift-pill {
    max-width: 100%;
    overflow-x: auto;
    white-space: nowrap;
  }
}
</style>
