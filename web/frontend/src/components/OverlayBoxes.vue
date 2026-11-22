<template>
  <div class="overlay-layer" v-if="geometry">
    <svg
      v-if="mode === 'segment'"
      class="overlay-svg"
      :viewBox="`0 0 ${geometry.width} ${geometry.height}`"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <polygon
        v-for="region in visibleDetections"
        :key="`poly-${region.id}`"
        class="seg-polygon"
        :points="pointsToAttr(region.points)"
      />
    </svg>

    <div
      v-for="row in visibleDetections"
      :key="`box-${row.id}`"
      class="bbox"
      :class="{ 'bbox--review': isReview(row) }"
      :style="boxStyle(row.bbox)"
    >
      <span class="bbox__label" :class="{ 'bbox__label--inside': labelInside(row.bbox) }">
        <template v-if="mode === 'detect'">
          {{ row.id }} <strong>{{ row.class }}</strong> [{{ pct(row.confidence) }}]
        </template>
        <template v-else-if="mode === 'ocr'">
          {{ row.id }} · {{ pct(row.confidence) }}
        </template>
        <template v-else>
          {{ row.id }} · AREA {{ pct(row.area_ratio, 1) }}
        </template>
      </span>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { pct } from '../lib/format'

const props = defineProps({
  result: { type: Object, default: null },
  threshold: { type: Number, default: 0.75 },
  mode: { type: String, default: 'detect' },
})

const geometry = computed(() => {
  const image = props.result?.image
  const width = Number(image?.width)
  const height = Number(image?.height)
  if (!width || !height) return null
  return { width, height }
})

const visibleDetections = computed(() => {
  const rows = props.result?.detections || props.result?.regions || []
  if (props.mode === 'segment') return rows
  return rows.filter((row) => {
    const conf = row.confidence
    return conf === null || conf === undefined || Number(conf) >= Number(props.threshold)
  })
})

function isReview(row) {
  return row.confidence !== null && row.confidence !== undefined && Number(row.confidence) < Number(props.threshold)
}

function boxStyle(bbox) {
  if (!Array.isArray(bbox) || bbox.length !== 4 || !geometry.value) return { display: 'none' }
  const [x1, y1, x2, y2] = bbox
  const { width, height } = geometry.value
  const left = (Math.min(x1, x2) / width) * 100
  const top = (Math.min(y1, y2) / height) * 100
  const w = (Math.abs(x2 - x1) / width) * 100
  const h = (Math.abs(y2 - y1) / height) * 100
  return {
    left: `${left}%`,
    top: `${top}%`,
    width: `${w}%`,
    height: `${h}%`,
  }
}

function labelInside(bbox) {
  if (!Array.isArray(bbox) || !geometry.value) return false
  return bbox[1] / geometry.value.height < 0.05
}

function pointsToAttr(points) {
  if (!Array.isArray(points)) return ''
  return points.map(([x, y]) => `${x},${y}`).join(' ')
}
</script>
