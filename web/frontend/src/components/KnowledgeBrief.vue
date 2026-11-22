<template>
  <div class="know-snippet" v-if="brief">
    <div class="know-snippet__head">
      <span class="know-snippet__title">{{ brief.headline || brief.label }}</span>
      <span class="know-snippet__tag">{{ brief.entry_count }} WIKI</span>
    </div>
    <p>{{ brief.summary || brief.tagline }}</p>
    <div class="know-snippet__foot">
      <span>{{ brief.name }} · 硬件档案</span>
      <router-link class="link-invert" :to="`/knowledge?class=${encodeURIComponent(brief.name)}`">
        [ 查看全部条目 ]
      </router-link>
    </div>
  </div>
</template>

<script setup>
defineProps({
  brief: { type: Object, default: null },
})
</script>
