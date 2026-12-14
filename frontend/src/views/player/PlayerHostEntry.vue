<template>
  <PlayerPortalView v-if="showPortal" />
  <PlayerLoginView v-else />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { usePlayerAuthStore } from '@/stores/playerAuth'
import PlayerLoginView from '@/views/player/PlayerLoginView.vue'
import PlayerPortalView from '@/views/player/PlayerPortalView.vue'

const route = useRoute()
const playerAuth = usePlayerAuthStore()

// 在独立极简域名 jg.mwdec25.cn 上，登录态和未登录态共用根路径 /，地址栏始终保持干净
const showPortal = computed(
  () => playerAuth.isLoggedIn || (typeof route.query.t === 'string' && Boolean(route.query.t.trim())),
)
</script>
