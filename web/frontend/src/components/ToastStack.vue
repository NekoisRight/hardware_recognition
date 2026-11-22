<template>
  <div class="toast-stack" aria-live="polite">
    <div
      v-for="item in toasts"
      :key="item.id"
      class="toast"
      :class="`toast--${item.type}`"
      @click="dismiss(item.id)"
    >
      {{ item.message }}
    </div>
  </div>
</template>

<script setup>
import { toasts, dismiss } from '../lib/toast'
</script>
