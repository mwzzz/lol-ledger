import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'
import { usePlayerAuthStore } from '@/stores/playerAuth'
import { useZjAuthStore } from '@/stores/zjAuth'
import { isPlayerPortalHost, PLAYER_HOST_PATH } from '@/utils/playerDomain'

const playerHost = isPlayerPortalHost()

const router = createRouter({
  history: createWebHistory(),
  routes: playerHost
    ? [
        {
          path: PLAYER_HOST_PATH,
          name: 'player-host',
          component: () => import('@/views/player/PlayerHostEntry.vue'),
          meta: { public: true, playerPortal: true },
        },
        {
          path: '/:pathMatch(.*)*',
          redirect: (to) => ({ path: PLAYER_HOST_PATH, query: to.query }),
        },
      ]
    : [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/quick-salary',
      name: 'quick-salary',
      component: () => import('@/views/QuickSalaryView.vue'),
      meta: { public: true },
    },
    {
      path: '/p/login',
      name: 'player-login',
      component: () => import('@/views/player/PlayerLoginView.vue'),
      meta: { public: true, playerPortal: true },
    },
    {
      path: '/p',
      name: 'player-portal',
      component: () => import('@/views/player/PlayerPortalView.vue'),
      meta: { playerPortal: true },
    },
    {
      path: '/zj/login',
      name: 'zj-login',
      component: () => import('@/views/zj/ZjLoginView.vue'),
      meta: { public: true, zj: true },
    },
    {
      path: '/zj',
      component: () => import('@/layouts/ZjLayout.vue'),
      meta: { zj: true },
      children: [
        {
          path: '',
          name: 'zj-query',
          component: () => import('@/views/zj/ZjQueryView.vue'),
        },
      ],
    },
    {
      path: '/',
      component: () => import('@/layouts/AppLayout.vue'),
      children: [
        {
          path: '',
          name: 'pos',
          component: () => import('@/views/PosWorkbenchView.vue'),
        },
        {
          path: 'players',
          name: 'players',
          redirect: (to) => ({ name: 'pos', query: to.query }),
        },
        {
          path: 'dashboard',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
        },
        {
          path: 'overview',
          name: 'overview',
          redirect: (to) => ({ name: 'dashboard', query: to.query }),
        },
        {
          path: 'summary',
          name: 'summary',
          redirect: (to) => ({ name: 'dashboard', query: to.query }),
        },
        {
          path: 'batches',
          redirect: (to) => ({ name: 'dashboard', query: to.query }),
        },
        {
          path: 'reports',
          name: 'reports',
          component: () => import('@/views/ReportsView.vue'),
        },
        {
          path: 'channel-finance',
          name: 'channel-finance',
          component: () => import('@/views/ChannelFinanceView.vue'),
          meta: { requiresAdmin: true },
        },
        {
          path: 'records',
          name: 'records',
          redirect: (to) => ({ name: 'reports', query: { ...to.query, tab: 'records' } }),
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
        },
        {
          path: 'tools',
          name: 'tools',
          component: () => import('@/views/ToolsView.vue'),
        },
        {
          path: 'tools/queue',
          name: 'queue',
          component: () => import('@/views/QueueView.vue'),
        },
        {
          path: 'tools/name-lists',
          name: 'name-lists',
          component: () => import('@/views/NameListView.vue'),
        },
        {
          path: 'tools/roster',
          name: 'roster',
          component: () => import('@/views/RosterView.vue'),
        },
        {
          path: 'tools/player-wall',
          name: 'player-wall',
          component: () => import('@/views/PlayerWallAdminView.vue'),
        },
        {
          path: 'tools/checkin',
          name: 'checkin',
          component: () => import('@/views/CheckinView.vue'),
        },
        {
          path: 'platform',
          name: 'platform',
          component: () => import('@/views/PlatformView.vue'),
          meta: { requiresSuperadmin: true },
        },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  // 玩家端有独立登录态，走独立分支，不能落到店员/超管规则里
  if (to.meta.playerPortal) {
    if (playerHost) return true
    const playerAuth = usePlayerAuthStore()
    if (to.name === 'player-login') {
      return true
    }
    // 专属链接 /p?t=xxx 放行给页面 onMounted 自动换取登录态
    if (typeof to.query.t === 'string' && to.query.t.trim()) {
      return true
    }
    if (!playerAuth.isLoggedIn) {
      return { name: 'player-login' }
    }
    return true
  }

  // 查战绩有自己的账号体系，走独立分支，不能落到记账的登录/超管规则里
  if (to.meta.zj) {
    const zjAuth = useZjAuthStore()
    if (to.name === 'zj-login') {
      return zjAuth.isLoggedIn ? { name: 'zj-query' } : true
    }
    if (!zjAuth.isLoggedIn) {
      return { name: 'zj-login', query: { redirect: to.fullPath } }
    }
    if (!zjAuth.user) {
      try {
        await zjAuth.fetchMe()
      } catch {
        zjAuth.clear()
        return { name: 'zj-login', query: { redirect: to.fullPath } }
      }
    }
    return true
  }

  const auth = useAuthStore()

  if (to.meta.public) {
    if (auth.isLoggedIn && to.name === 'login') {
      return { name: auth.isSuperadmin ? 'platform' : 'pos' }
    }
    return true
  }

  if (!auth.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (!auth.user) {
    try {
      await auth.fetchMe()
    } catch {
      auth.reset()
      return { name: 'login', query: { redirect: to.fullPath } }
    }
  }

  void auth.refreshIfNeeded()

  // 开发者只管商家与账号，不进入门店业务页面
  if (auth.isSuperadmin && to.name !== 'platform') {
    return { name: 'platform' }
  }

  if (to.meta.requiresSuperadmin && !auth.isSuperadmin) {
    ElMessage.warning('只有开发者账号可以打开这个页面')
    return { name: 'pos' }
  }

  if (to.meta.requiresAdmin && !auth.isAdmin) {
    ElMessage.warning('只有管理员可以打开这个页面')
    return { name: 'pos' }
  }

  return true
})

export default router
