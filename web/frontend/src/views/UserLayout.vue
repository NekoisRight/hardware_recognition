<template>
  <div class="page">
    <SiteHeader variant="user" />
    <router-view />
    <SiteFooter />
  </div>
</template>

<script setup>
import { watch } from 'vue'
import { useRoute } from 'vue-router'
import SiteFooter from '../components/SiteFooter.vue'
import SiteHeader from '../components/SiteHeader.vue'

const route = useRoute()

watch(
  () => route.meta.title,
  (title) => {
    document.title = title
      ? `${title} · OPTIC-ARCHIVE // 视觉识别评测终端`
      : 'OPTIC-ARCHIVE // 视觉识别评测终端'
  },
  { immediate: true },
)
</script>
