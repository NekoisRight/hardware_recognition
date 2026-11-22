<template>
  <details class="raw" :open="defaultOpen">
    <summary>
      RAW JSON
      <span class="spacer"></span>
      <span class="label" style="letter-spacing: 0.08em">{{ bytes }} BYTES</span>
    </summary>
    <div class="raw__body">
      <div class="raw__tools">
        <button class="btn btn--sm" type="button" @click.prevent.stop="copy">[ COPY RESULT ]</button>
      </div>
      <pre>{{ json }}</pre>
    </div>
  </details>
</template>

<script setup>
import { computed } from 'vue'
import { toastError, toastOk } from '../lib/toast'

const props = defineProps({
  data: { type: [Object, Array], default: null },
  defaultOpen: { type: Boolean, default: false },
})

const json = computed(() => (props.data ? JSON.stringify(props.data, null, 2) : ''))
const bytes = computed(() => new Blob([json.value]).size)

async function copy() {
  if (!json.value) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(json.value)
    } else {
      const area = document.createElement('textarea')
      area.value = json.value
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      document.body.removeChild(area)
    }
    toastOk('识别结果 JSON 已复制到剪贴板')
  } catch {
    toastError('复制失败，请手动选择文本')
  }
}
</script>
