<template>
  <main class="container">
    <div class="page-head">
      <div>
        <span class="eyebrow">SECTION 04 · PERSONAL ARCHIVE</span>
        <h1 class="page-title">我的<em>测试记录</em></h1>
        <p class="page-sub">
          每一次段位测试都会归档在这里：分数、等级、评价、用时与逐题明细。管理员拥有同样的查看权限，
          并可以删除任意一条记录。
        </p>
      </div>
      <div class="row gap-8" style="flex-wrap: wrap">
        <router-link class="btn btn--accent" to="/quiz">[ 开始新测试 ]</router-link>
        <button class="btn" type="button" :disabled="loading" @click="loadAll">
          {{ loading ? '刷新中…' : '[ 刷新 ]' }}
        </button>
      </div>
    </div>

    <div class="stat-grid">
      <div class="stat-tile">
        <div class="stat-tile__label">TOTAL ATTEMPTS / 测试次数</div>
        <div class="stat-tile__value">{{ stats?.attempts ?? 0 }}</div>
        <div class="stat-tile__foot">ALL TIME</div>
      </div>
      <div class="stat-tile">
        <div class="stat-tile__label">BEST SCORE / 最佳成绩</div>
        <div class="stat-tile__value">
          {{ stats?.best_score ?? 0 }}<small> / 5</small>
        </div>
        <div class="stat-tile__foot">
          {{ bestLevel?.code || '—' }} · {{ bestLevel?.title || '尚无记录' }}
        </div>
      </div>
      <div class="stat-tile">
        <div class="stat-tile__label">AVERAGE / 平均分</div>
        <div class="stat-tile__value">{{ stats?.avg_score ?? 0 }}</div>
        <div class="stat-tile__foot">PER ATTEMPT</div>
      </div>
      <div class="stat-tile">
        <div class="stat-tile__label">QUESTION VOLUME / 累计题目</div>
        <div class="stat-tile__value">{{ stats?.total_questions ?? 0 }}</div>
        <div class="stat-tile__foot">ANSWERED QUESTIONS</div>
      </div>
    </div>

    <div class="history-panel">
      <div class="table-panel__head" style="border: 0; border-bottom: 1px solid var(--line)">
        <span>QUIZ ATTEMPTS · {{ attempts.length }} RECORDS</span>
        <span class="spacer"></span>
        <span class="label">@{{ authState.user?.username }} · {{ roleLabel }}</span>
      </div>

      <div class="table-scroll" style="border: 0">
        <table class="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>SUBMITTED</th>
              <th class="num">SCORE</th>
              <th>LEVEL</th>
              <th>VERDICT</th>
              <th class="num">TIME</th>
              <th>ACTION</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in attempts" :key="row.id">
              <td class="cell-id">{{ row.id }}</td>
              <td>{{ fmtDateTime(row.created_at) }}</td>
              <td class="num">{{ row.score }} / {{ row.total }}</td>
              <td>
                <span class="mono" :class="toneClass(row.level_code)">{{ row.level_code }}</span>
                <span class="muted" style="font-size: 9px"> · {{ row.level_title }}</span>
              </td>
              <td style="max-width: 280px">
                <span class="muted" style="font-family: var(--sans); font-size: 11px">
                  {{ truncate(row.verdict, 46) }}
                </span>
              </td>
              <td class="num">{{ fmtDuration(row.duration_ms) }}</td>
              <td>
                <button class="btn btn--sm" type="button" @click="openDetail(row.id)">
                  [ 明细 ]
                </button>
              </td>
            </tr>
            <tr v-if="!attempts.length">
              <td colspan="7">
                <div class="table-empty">
                  还没有测试记录 — 去完成一次段位测试，成绩会自动归档
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="table-panel__foot">
        <span>每页最多 50 条 · 按提交时间倒序</span>
        <span class="spacer"></span>
        <router-link class="link-invert" to="/quiz">[ 再测一次 ]</router-link>
      </div>
    </div>

    <ModalDialog v-if="detail" title="ATTEMPT DETAIL / 成绩明细" @close="detail = null">
      <div v-if="detailLoading" class="empty"><strong>读取中</strong>LOADING…</div>
      <template v-else>
        <div class="row" style="justify-content: space-between; gap: 12px; flex-wrap: wrap">
          <div>
            <div class="label">ATTEMPT #{{ detail.id }}</div>
            <div class="serif" style="font-size: 30px; font-weight: 700; line-height: 1.1">
              {{ detail.score }} / {{ detail.total }}
            </div>
            <div class="mono" style="font-size: 9px; margin-top: 4px">
              {{ fmtDateTime(detail.created_at) }} · {{ fmtDuration(detail.duration_ms) }}
            </div>
          </div>
          <div style="text-align: right">
            <span class="stamp stamp--pass">{{ detail.level_code }} · {{ detail.level_title }}</span>
          </div>
        </div>
        <p class="notice" style="margin: 12px 0">{{ detail.verdict }}</p>
        <div class="table-scroll" style="border: 1px solid var(--line)">
          <table class="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>YOUR</th>
                <th>ANSWER</th>
                <th>STATUS</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in detail.detail?.questions || []" :key="row.id">
                <td class="cell-id">Q{{ String(row.index).padStart(2, '0') }}</td>
                <td>{{ row.your_choice_label }}</td>
                <td class="cell-class">{{ row.correct_label }}</td>
                <td>
                  <span class="mono" :class="row.correct ? 'green' : 'danger'">
                    {{ row.correct ? 'PASS' : 'FAIL' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </ModalDialog>
  </main>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import ModalDialog from '../../components/ModalDialog.vue'
import { api } from '../../lib/api'
import { authState } from '../../lib/auth'
import { fmtDateTime, fmtDuration, truncate } from '../../lib/format'
import { toastError } from '../../lib/toast'

const stats = ref(null)
const attempts = ref([])
const loading = ref(false)
const detail = ref(null)
const detailLoading = ref(false)

const bestLevel = computed(() => {
  const code = stats.value?.best_level
  if (!code) return null
  return {
    S: { code: 'S', title: '硅基先知' },
    A: { code: 'A', title: '硬件鉴赏家' },
    B: { code: 'B', title: '装机学徒' },
    C: { code: 'C', title: '规格书翻页员' },
    D: { code: 'D', title: '静电手环未接地' },
  }[code]
})

const roleLabel = computed(() => (authState.user?.role === 'admin' ? 'ADMIN' : 'USER'))

function toneClass(code) {
  return { S: 'accent', A: 'green', B: '', C: 'muted', D: 'danger' }[code] || ''
}

async function loadAll() {
  loading.value = true
  try {
    const [statsData, history] = await Promise.all([
      api('/quiz/stats'),
      api('/quiz/history', { params: { limit: 50 } }),
    ])
    stats.value = statsData
    attempts.value = history.attempts || []
  } catch (err) {
    toastError(err.message || '记录加载失败')
  } finally {
    loading.value = false
  }
}

async function openDetail(id) {
  detailLoading.value = true
  detail.value = { id }
  try {
    detail.value = await api(`/quiz/attempt/${id}`)
  } catch (err) {
    detail.value = null
    toastError(err.message || '明细读取失败')
  } finally {
    detailLoading.value = false
  }
}

onMounted(loadAll)
</script>
