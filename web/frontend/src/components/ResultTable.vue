<template>
  <div class="table-scroll">
    <table class="data-table">
      <thead>
        <tr>
          <th>ID</th>
          <th>{{ mode === 'detect' ? 'CLASS' : 'TYPE' }}</th>
          <th class="num">{{ mode === 'segment' ? 'AREA' : 'CONF' }}</th>
          <th>BBOX [x1, y1, x2, y2]</th>
          <th class="num">{{ mode === 'segment' ? 'VERT' : 'LAT' }}</th>
          <th>{{ mode === 'detect' ? 'VERDICT' : 'NOTE' }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in visibleRows" :key="row.id">
          <td class="cell-id">{{ row.id }}</td>
          <td class="cell-class">{{ displayName(row) }}</td>
          <td class="num">
            <template v-if="mode === 'segment'">{{ pct(row.area_ratio, 1) }}</template>
            <template v-else>{{ pct(row.confidence) }}</template>
          </td>
          <td class="cell-bbox">{{ bboxText(row.bbox) }}</td>
          <td class="num">
            <template v-if="mode === 'segment'">{{ row.vertices ?? '—' }}</template>
            <template v-else>{{ row.latency_ms != null ? `${row.latency_ms.toFixed(0)}ms` : '—' }}</template>
          </td>
          <td>
            <span v-if="mode === 'detect'" class="mono" :class="confidenceClass(row)">
              {{ confidenceClass(row) }}
            </span>
            <span v-else-if="mode === 'ocr'" class="mono muted">CANDIDATE</span>
            <span v-else class="mono muted">TRACE</span>
          </td>
        </tr>
        <tr v-if="!visibleRows.length">
          <td colspan="6">
            <div class="table-empty">
              {{ allRows.length ? '当前阈值下没有结果 / FILTERED BY THRESHOLD' : '暂无结果 / NO RESULT' }}
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <div class="row" style="justify-content: space-between; margin-top: 5px">
    <span class="label">{{ visibleRows.length }} / {{ allRows.length }} OBJECTS DISPLAYED</span>
    <span class="label">THRESHOLD ≥ {{ Number(threshold).toFixed(2) }}</span>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { bboxText, classLabel, pct } from '../lib/format'

const props = defineProps({
  result: { type: Object, default: null },
  threshold: { type: Number, default: 0.75 },
  mode: { type: String, default: 'detect' },
})

const allRows = computed(() => props.result?.detections || props.result?.regions || [])

const visibleRows = computed(() => {
  if (props.mode === 'segment') return allRows.value
  return allRows.value.filter((row) => {
    const conf = row.confidence
    return conf === null || conf === undefined || Number(conf) >= Number(props.threshold)
  })
})

function displayName(row) {
  if (props.mode === 'detect') return classLabel(row.class || row.label)
  if (props.mode === 'ocr') return 'TEXT LINE'
  return row.label || 'CONTOUR'
}

function confidenceClass(row) {
  if (row.confidence == null) return 'REVIEW'
  return Number(row.confidence) >= Number(props.threshold) ? 'MATCH' : 'REVIEW'
}
</script>
