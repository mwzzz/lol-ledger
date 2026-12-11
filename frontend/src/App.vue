<template>
  <router-view />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'

import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'

const app = useAppStore()
const auth = useAuthStore()

let renewTimer: number | null = null

function checkSessionRefresh() {
  if (document.visibilityState === 'hidden') return
  void auth.refreshIfNeeded()
}

onMounted(() => {
  app.applyTheme()
  checkSessionRefresh()
  document.addEventListener('visibilitychange', checkSessionRefresh)
  window.addEventListener('focus', checkSessionRefresh)
  renewTimer = window.setInterval(checkSessionRefresh, 30 * 60 * 1000)
})

onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', checkSessionRefresh)
  window.removeEventListener('focus', checkSessionRefresh)
  if (renewTimer !== null) {
    window.clearInterval(renewTimer)
    renewTimer = null
  }
})
</script>
