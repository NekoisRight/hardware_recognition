<template>
  <router-view />
  <ToastStack />
</template>

<script setup>
import { onMounted } from 'vue'
import ToastStack from './components/ToastStack.vue'
import { authState, refreshMe } from './lib/auth'

onMounted(async () => {
  if (!authState.token) return
  try {
    await refreshMe()
  } catch {
    /* 401 已由 api / auth 统一处理 */
  }
})
</script>
