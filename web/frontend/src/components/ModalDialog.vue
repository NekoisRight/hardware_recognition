<template>
  <teleport to="body">
    <div class="modal-mask" @click.self="close">
      <div class="modal" role="dialog" aria-modal="true" :aria-label="title">
        <div class="modal__head">
          <span>{{ title }}</span>
          <button class="icon-btn" type="button" style="width: 24px; height: 24px" @click="close">
            ✕
          </button>
        </div>
        <div class="modal__body">
          <slot />
        </div>
        <div v-if="$slots.footer" class="modal__foot">
          <slot name="footer" />
        </div>
      </div>
    </div>
  </teleport>
</template>

<script setup>
import { onBeforeUnmount, onMounted } from 'vue'

const props = defineProps({
  title: { type: String, default: 'DIALOG' },
})

const emit = defineEmits(['close'])

function close() {
  emit('close')
}

function onKeydown(event) {
  if (event.key === 'Escape') close()
}

onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => document.removeEventListener('keydown', onKeydown))
</script>
