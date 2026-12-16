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

// 在独立极简域名 jg.mwdec25.cn 上，玩家端挂在 /p（根路径是频道官网），登录态和未登录态共用该路径
const showPortal = computed(
  () => playerAuth.isLoggedIn || (typeof route.query.t === 'string' && Boolean(route.query.t.trim())),
)
</script>
