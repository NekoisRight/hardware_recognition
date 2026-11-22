<template>
  <div class="table-scroll">
    <table class="data-table">
      <thead>
        <tr>
          <th>MODEL</th>
          <th>TOP-1</th>
          <th class="num">CONF</th>
          <th class="num">ACC</th>
          <th class="num">LAT</th>
          <th>STATUS</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in models" :key="row.key">
          <td>
            <div class="mono" style="font-size: 10px">{{ row.label }}</div>
            <div class="label" style="font-size: 8px; margin-top: 1px">
              {{ row.arch || '—' }} · {{ row.img_size || '—' }}px · {{ row.params_human || '—' }}
            </div>
          </td>
          <td class="cell-class">{{ row.top1_label || row.top1 || '—' }}</td>
          <td class="num">{{ row.confidence != null ? pct(row.confidence) : '—' }}</td>
          <td class="num">{{ row.accuracy != null ? pct(row.accuracy) : '—' }}</td>
          <td class="num">{{ row.latency_ms != null ? `${row.latency_ms.toFixed(1)}ms` : '—' }}</td>
          <td>
            <span class="mono" :class="statusClass(row)">{{ statusText(row) }}</span>
          </td>
        </tr>
        <tr v-if="!models.length">
          <td colspan="6"><div class="table-empty">暂无模型对比数据 / NO MODEL ROWS</div></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { pct } from '../lib/format'

const props = defineProps({
  result: { type: Object, default: null },
  deployedKey: { type: String, default: 'student_kd_mnv3' },
})

const models = computed(() => props.result?.models || [])

function statusText(row) {
  if (row.status === 'error') return 'ERROR'
  if (row.status === 'missing') return 'MISSING'
  if (row.key === props.deployedKey) return 'DEPLOYED'
  if (row.status === 'MATCH') return 'MATCH'
  return 'REVIEW'
}

function statusClass(row) {
  if (row.status === 'error' || row.status === 'missing') return 'danger'
  if (row.key === props.deployedKey) return 'accent'
  return row.status === 'MATCH' ? 'green' : 'muted'
}
</script>
