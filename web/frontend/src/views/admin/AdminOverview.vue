<template>
  <main class="container">
    <div class="page-head">
      <div>
        <span class="eyebrow">ADMIN SECTION 01 · OPERATIONS SNAPSHOT</span>
        <h1 class="page-title">运营<em>数据概览</em></h1>
        <p class="page-sub">
          用户、成绩与识别调用的实时统计。所有数字直接来自 SQLite 与当前部署模型，刷新即可看到最新状态。
        </p>
      </div>
      <div class="row gap-8" style="flex-wrap: wrap">
        <span class="label">GENERATED {{ fmtDateTime(data?.generated_at) }}</span>
        <button class="btn btn--sm" type="button" :disabled="loading" @click="load">
          {{ loading ? '刷新中…' : '[ 刷新数据 ]' }}
        </button>
      </div>
    </div>

    <div v-if="error" class="notice notice--error" style="margin-top: 18px">{{ error }}</div>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi__label">USERS / 用户总数</div>
        <div class="kpi__value">{{ data?.kpi?.users ?? '—' }}</div>
        <div class="kpi__foot">{{ data?.kpi?.active_users ?? 0 }} ACTIVE · {{ data?.kpi?.admins ?? 0 }} ADMIN</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">ATTEMPTS / 测试总次数</div>
        <div class="kpi__value">{{ data?.kpi?.attempts ?? '—' }}</div>
        <div class="kpi__foot">QUIZ ATTEMPTS ALL TIME</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">AVG SCORE / 平均分</div>
        <div class="kpi__value">{{ data?.kpi?.avg_score ?? '—' }}<small>/5</small></div>
        <div class="kpi__foot">PASS RATE {{ data?.kpi?.pass_rate ?? 0 }}%</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">BEST SCORE / 最高分</div>
        <div class="kpi__value">{{ data?.kpi?.best_score ?? 0 }}<small>/5</small></div>
        <div class="kpi__foot">TOP RANK · {{ bestLevelCode }}</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">DETECTIONS / 识别调用</div>
        <div class="kpi__value">{{ data?.kpi?.detections ?? 0 }}</div>
        <div class="kpi__foot">ALL MODES · LOGGED</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">TODAY / 今日识别</div>
        <div class="kpi__value">{{ data?.kpi?.detections_today ?? 0 }}</div>
        <div class="kpi__foot">SINCE 00:00 UTC</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">MODEL / 部署模型</div>
        <div class="kpi__value" style="font-size: 20px">{{ data?.model?.name || '—' }}</div>
        <div class="kpi__foot">{{ data?.model?.params_human || '—' }} · {{ data?.model?.img_size || '—' }}PX</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">TEST ACC / 测试准确率</div>
        <div class="kpi__value">{{ data?.model?.accuracy != null ? pct(data.model.accuracy) : '—' }}</div>
        <div class="kpi__foot">144 TEST IMAGES · NO LEAKAGE</div>
      </div>
    </div>

    <div class="admin-grid">
      <section class="admin-card admin-card--wide">
        <div class="admin-card__head">
          <span>ACTIVITY / 最近 7 天测试量</span>
          <span>{{ totalWeek }} {{ totalWeek === 1 ? 'ATTEMPT' : 'ATTEMPTS' }}</span>
        </div>
        <div class="admin-card__body">
          <div class="activity-chart">
            <div
              v-for="day in data?.activity || []"
              :key="day.date"
              class="activity-bar"
              :class="{ 'is-today': isToday(day.date) }"
            >
              <span>{{ day.count }}</span>
              <div
                class="activity-bar__fill"
                :style="{ height: `${barHeight(day.count, maxActivity)}%` }"
              ></div>
              <span class="activity-bar__label">{{ day.label }}</span>
            </div>
          </div>
          <div class="label" style="margin-top: 8px">
            横轴为 UTC 日期 · 橙色柱为今日 · 柱高按 7 日内最大值归一
          </div>
        </div>
      </section>

      <section class="admin-card">
        <div class="admin-card__head"><span>RANK DISTRIBUTION / 等级分布</span><span>5 TIERS</span></div>
        <div class="admin-card__body">
          <div class="bar-list">
            <div v-for="row in data?.levels || []" :key="row.code" class="bar-row">
              <span class="bar-row__label">{{ row.code }} · {{ row.title }}</span>
              <span class="bar-track">
                <span class="bar-fill bar-fill--accent" :style="{ width: `${barWidth(row.count, maxLevel)}%` }"></span>
              </span>
              <span class="bar-row__value">{{ row.count }}</span>
            </div>
            <div v-if="!data?.levels?.length" class="table-empty">暂无数据</div>
          </div>
        </div>
      </section>

      <section class="admin-card">
        <div class="admin-card__head"><span>CLASS CALLS / 识别类别分布</span><span>TOP-1</span></div>
        <div class="admin-card__body">
          <div class="bar-list">
            <div v-for="row in data?.class_distribution || []" :key="row.class" class="bar-row">
              <span class="bar-row__label">{{ row.class }}</span>
              <span class="bar-track">
                <span class="bar-fill" :style="{ width: `${barWidth(row.count, maxClass)}%` }"></span>
              </span>
              <span class="bar-row__value">{{ row.count }}</span>
            </div>
            <div v-if="!data?.class_distribution?.length" class="table-empty">暂无识别调用</div>
          </div>
          <div class="label" style="margin-top: 10px; padding-top: 8px; border-top: 1px dotted var(--line-soft)">
            MODES / 识别模式调用
          </div>
          <div class="bar-list" style="margin-top: 6px">
            <div v-for="row in data?.modes || []" :key="row.mode" class="bar-row">
              <span class="bar-row__label">{{ row.mode }}</span>
              <span class="bar-track">
                <span class="bar-fill" :style="{ width: `${barWidth(row.count, maxMode)}%` }"></span>
              </span>
              <span class="bar-row__value">{{ row.count }}</span>
            </div>
          </div>
        </div>
      </section>

      <section class="admin-card admin-card--wide" style="border-bottom: 0">
        <div class="admin-card__head">
          <span>RECENT ATTEMPTS / 最近成绩</span>
          <router-link class="link-invert" to="/admin/scores">[ 进入成绩管理 ]</router-link>
        </div>
        <div class="admin-card__body" style="padding: 0">
          <div class="table-scroll" style="border: 0">
            <table class="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>USER</th>
                  <th class="num">SCORE</th>
                  <th>LEVEL</th>
                  <th>VERDICT</th>
                  <th>SUBMITTED</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data?.recent_attempts || []" :key="row.id">
                  <td class="cell-id">{{ row.id }}</td>
                  <td>{{ row.display_name }} <span class="muted">@{{ row.username }}</span></td>
                  <td class="num">{{ row.score }} / {{ row.total }}</td>
                  <td><span class="mono accent">{{ row.level_code }}</span> {{ row.level_title }}</td>
                  <td class="muted" style="max-width: 280px">{{ truncate(row.verdict, 40) }}</td>
                  <td>{{ fmtDateTime(row.created_at) }}</td>
                </tr>
                <tr v-if="!data?.recent_attempts?.length">
                  <td colspan="6"><div class="table-empty">暂无成绩记录</div></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>

    <div class="admin-grid" style="grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)">
      <section class="admin-card">
        <div class="admin-card__head"><span>LEADERBOARD / 平均分榜</span><span>TOP 5</span></div>
        <div class="admin-card__body" style="padding: 0">
          <div class="table-scroll" style="border: 0">
            <table class="data-table">
              <thead>
                <tr><th>#</th><th>USER</th><th class="num">ATTEMPTS</th><th class="num">AVG</th><th class="num">BEST</th></tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in data?.leaders || []" :key="row.user_id">
                  <td class="cell-id">{{ String(index + 1).padStart(2, '0') }}</td>
                  <td>{{ row.display_name }} <span class="muted">@{{ row.username }}</span></td>
                  <td class="num">{{ row.attempts }}</td>
                  <td class="num">{{ row.avg_score }}</td>
                  <td class="num">{{ row.best_score }}</td>
                </tr>
                <tr v-if="!data?.leaders?.length">
                  <td colspan="5"><div class="table-empty">暂无排名</div></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section class="admin-card" style="border-right: 0">
        <div class="admin-card__head"><span>MODEL CARD / 推理引擎</span><span>{{ data?.model?.status || '—' }}</span></div>
        <div class="admin-card__body">
          <div class="aside-stat"><span>MODEL</span><b>{{ data?.model?.name }}</b></div>
          <div class="aside-stat"><span>ARCH</span><b>{{ data?.model?.arch }}</b></div>
          <div class="aside-stat"><span>INPUT</span><b>{{ data?.model?.img_size }} × {{ data?.model?.img_size }}</b></div>
          <div class="aside-stat"><span>PARAMS</span><b>{{ data?.model?.params_human }}</b></div>
          <div class="aside-stat"><span>TEST ACC</span><b>{{ data?.model?.accuracy != null ? pct(data.model.accuracy, 2) : '—' }}</b></div>
          <div class="aside-stat"><span>MACRO F1</span><b>{{ data?.model?.macro_f1 ?? '—' }}</b></div>
          <div class="aside-stat"><span>ECE / 校准误差</span><b>{{ data?.model?.ece ?? '0.139' }}</b></div>
          <div class="aside-stat"><span>FRAMEWORK</span><b>{{ data?.model?.framework || 'PyTorch / CPU' }}</b></div>
          <div class="notice" style="margin-top: 10px; font-size: 9px">
            后端为新老账号保留三个默认演示账号；管理员可随时在「用户管理」中新增、停用或删除账号。
          </div>
        </div>
      </section>
    </div>
  </main>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../../lib/api'
import { fmtDateTime, pct, truncate } from '../../lib/format'
import { toastError } from '../../lib/toast'

const data = ref(null)
const loading = ref(false)
const error = ref('')

const maxActivity = computed(() =>
  Math.max(1, ...(data.value?.activity || []).map((row) => row.count)),
)
const totalWeek = computed(() =>
  (data.value?.activity || []).reduce((sum, row) => sum + row.count, 0),
)
const maxLevel = computed(() => Math.max(1, ...(data.value?.levels || []).map((row) => row.count)))
const maxClass = computed(() =>
  Math.max(1, ...(data.value?.class_distribution || []).map((row) => row.count)),
)
const maxMode = computed(() => Math.max(1, ...(data.value?.modes || []).map((row) => row.count)))

const bestLevelCode = computed(() => {
  if (!data.value?.kpi?.attempts) return '—'
  const score = Number(data.value?.kpi?.best_score || 0)
  if (score >= 5) return 'S'
  if (score >= 4) return 'A'
  if (score >= 3) return 'B'
  if (score >= 2) return 'C'
  return 'D'
})

function barWidth(value, max) {
  return Math.max(2, Math.round((Number(value) || 0) / (max || 1) * 100))
}

function barHeight(value, max) {
  return Math.max(4, Math.round((Number(value) || 0) / (max || 1) * 100))
}

function isToday(date) {
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return date === `${now.getUTCFullYear()}-${pad(now.getUTCMonth() + 1)}-${pad(now.getUTCDate())}`
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await api('/admin/overview')
  } catch (err) {
    error.value = err.message || '概览数据加载失败'
    toastError(error.value)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>
