<template>
  <main class="container">
    <!-- ------------------------------------------------ 介绍 -->
    <template v-if="phase === 'intro'">
      <div class="page-head">
        <div>
          <span class="eyebrow">SECTION 03 · EYE EXAMINATION</span>
          <h1 class="page-title">硬件辨识<em>段位测试</em></h1>
          <p class="page-sub">
            从清洗后测试集里随机抽取 5 张硬件图，每类一张。四选一，交卷后立即给分、评级，并生成一段偏极客风的评价。
            成绩会写入「我的记录」，管理员可在后台查看全部答题明细。
          </p>
        </div>
        <div class="stack" style="align-items: flex-end; gap: 2px">
          <span class="label">PERSONAL BEST</span>
          <span class="mono" style="font-size: 22px">
            {{ stats?.best_score ?? 0 }} <span class="muted" style="font-size: 11px">/ 5</span>
          </span>
          <span class="label">
            {{ stats?.attempts || 0 }} {{ (stats?.attempts || 0) === 1 ? 'ATTEMPT' : 'ATTEMPTS' }}
            · AVG {{ stats?.avg_score ?? 0 }}
          </span>
        </div>
      </div>

      <div class="quiz-intro">
        <div class="quiz-intro__main">
          <span class="label">PLATE 03 · FIG. E — BLIND IDENTIFICATION</span>
          <h2 class="quiz-bigtitle">五张图，<br /><em>五个段位</em></h2>
          <ol class="rule-list">
            <li v-for="rule in rules" :key="rule">{{ rule }}</li>
          </ol>
          <div class="row gap-12" style="margin-top: 22px; flex-wrap: wrap">
            <button class="btn btn--accent" type="button" :disabled="starting" @click="startQuiz">
              <span v-if="starting" class="spinner"></span>
              {{ starting ? '生成题目…' : '[ 开始测试 ]' }}
            </button>
            <router-link class="btn" to="/history">[ 我的记录 ]</router-link>
            <router-link class="btn" to="/knowledge">[ 先去复习 ]</router-link>
          </div>
          <div v-if="error" class="notice notice--error" style="margin-top: 14px">{{ error }}</div>
        </div>

        <aside class="quiz-intro__side">
          <div class="control-title"><span>RANK LADDER / 等级制度</span><b>5 TIERS</b></div>
          <div class="ladder">
            <div
              v-for="level in ladder"
              :key="level.code"
              class="ladder__row"
              :class="{ 'is-current': stats?.best_level === level.code }"
            >
              <span class="ladder__code">{{ level.code }}</span>
              <span class="ladder__title">
                {{ level.title }}
                <small>{{ level.en }}</small>
              </span>
              <span class="ladder__score">{{ level.min_score }}–{{ level.max_score }} / 5</span>
            </div>
          </div>
          <p class="label" style="margin-top: 10px; line-height: 1.8">
            等级按答对题数判定；S 级为满分，D 级为 0–1 题。每次提交都会随机抽取一条同等级评价。
          </p>
        </aside>
      </div>

      <div class="protocol-strip">
        <div class="protocol-cell">
          <span class="protocol-cell__num">01</span>
          <div>
            <b>随机抽题</b>
            <p>从清洗后测试集抽取 5 张图片，CPU / GPU / 内存条 / 水冷 / 风冷各一张，顺序打乱。</p>
          </div>
        </div>
        <div class="protocol-cell">
          <span class="protocol-cell__num">02</span>
          <div>
            <b>四选一作答</b>
            <p>每道题给出四个类别选项；选择后按「下一题」，交卷前可以返回修改。</p>
          </div>
        </div>
        <div class="protocol-cell">
          <span class="protocol-cell__num">03</span>
          <div>
            <b>段位评定</b>
            <p>按答对题数评定 S / A / B / C / D 段位，生成极客评价并归档到我的记录。</p>
          </div>
        </div>
      </div>
      <div class="exam-scope">
        <span class="label">考点范围 / SCOPE</span>
        <router-link
          v-for="name in ['CPU', 'GPU', '内存条', '水冷', '风冷']"
          :key="name"
          class="tag tag--accent"
          :to="`/knowledge?class=${encodeURIComponent(name)}`"
        >
          {{ name }}
        </router-link>
        <span class="label" style="margin-left: auto">答错不扣分 · 交卷后查看逐题解析</span>
      </div>
    </template>

    <!-- ------------------------------------------------ 答题 -->
    <template v-else-if="phase === 'playing' && currentQuestion">
      <div class="page-head">
        <div>
          <span class="eyebrow">SECTION 03 · QUESTION {{ currentIndex + 1 }} OF {{ questions.length }}</span>
          <h1 class="page-title">这张图属于<em>哪一类硬件</em>？</h1>
          <p class="page-sub">四选一 · 点击选项后按「下一题」继续。交卷后不可修改，总用时会记录进成绩单。</p>
        </div>
        <div class="stack" style="align-items: flex-end; gap: 2px">
          <span class="label">ELAPSED</span>
          <span class="mono" style="font-size: 22px">{{ fmtClock(elapsed) }}</span>
          <span class="label">{{ Object.keys(answers).length }} / {{ questions.length }} ANSWERED</span>
        </div>
      </div>

      <div class="quiz-stage">
        <div class="quiz-progress">
          <span>PROGRESS</span>
          <div class="quiz-dots">
            <span
              v-for="(question, index) in questions"
              :key="question.id"
              class="quiz-dot"
              :class="{
                'is-done': answers[question.id],
                'is-current': index === currentIndex,
              }"
            ></span>
          </div>
          <span>{{ String(currentIndex + 1).padStart(2, '0') }} / {{ String(questions.length).padStart(2, '0') }}</span>
        </div>

        <div class="quiz-body">
          <div class="quiz-image">
            <img :src="mediaUrl(currentQuestion.image_url)" :alt="`第 ${currentIndex + 1} 题硬件图片`" />
            <span class="viewport__badge">QUESTION_{{ String(currentIndex + 1).padStart(2, '0') }}</span>
            <span class="viewport__badge viewport__badge--right">BLIND TEST</span>
          </div>

          <div class="quiz-questions">
            <h2 class="quiz-question-title">请选择硬件类别</h2>
            <p class="quiz-question-sub">SELECT ONE · HARDWARE CLASSIFICATION</p>

            <div class="option-list">
              <button
                v-for="(option, index) in currentQuestion.options"
                :key="option.value"
                class="option-btn"
                :class="{ 'is-selected': answers[currentQuestion.id] === option.value }"
                type="button"
                @click="selectOption(option.value)"
              >
                <span class="option-btn__key">{{ optionKeys[index] }}</span>
                <span>
                  <span class="option-btn__name">{{ option.value }}</span>
                  <span class="option-btn__en">{{ option.label }}</span>
                </span>
                <span class="option-btn__state">
                  {{ answers[currentQuestion.id] === option.value ? 'SELECTED' : 'SELECT' }}
                </span>
              </button>
            </div>

            <div v-if="error" class="notice notice--error" style="margin-top: 12px">{{ error }}</div>
          </div>
        </div>

        <div class="quiz-footer">
          <span class="quiz-footer__hint">
            QID {{ currentQuestion.id }} · IMAGE ARCHIVED · BLIND TEST
          </span>
          <span class="spacer"></span>
          <button
            class="btn"
            type="button"
            :disabled="currentIndex === 0"
            @click="prevQuestion"
          >
            [ 上一题 ]
          </button>
          <button
            v-if="currentIndex < questions.length - 1"
            class="btn btn--accent"
            type="button"
            :disabled="!answers[currentQuestion.id]"
            @click="nextQuestion"
          >
            [ 下一题 ]
          </button>
          <button
            v-else
            class="btn btn--accent"
            type="button"
            :disabled="submitting || answeredCount < questions.length"
            @click="submitQuiz"
          >
            <span v-if="submitting" class="spinner"></span>
            {{ submitting ? '判分中…' : '[ 交卷并评分 ]' }}
          </button>
        </div>
      </div>
    </template>

    <!-- ------------------------------------------------ 成绩 -->
    <template v-else-if="phase === 'result' && result">
      <div class="page-head">
        <div>
          <span class="eyebrow">SECTION 03 · TEST COMPLETE</span>
          <h1 class="page-title">成绩单 · <em>段位评定</em></h1>
          <p class="page-sub">
            本次答对 {{ result.score }} / {{ result.total }} 题，用时 {{ fmtDuration(result.duration_ms) }}。
            成绩已写入数据库（attempt #{{ result.attempt_id }}），可在「我的记录」与后台成绩记录中查到。
          </p>
        </div>
        <div class="stack" style="align-items: flex-end; gap: 2px">
          <span class="label">SUBMITTED AT</span>
          <span class="mono" style="font-size: 12px">{{ fmtDateTime(result.created_at) }}</span>
        </div>
      </div>

      <div class="result-hero">
        <div class="result-score">
          <span class="label">SCORE / 得分</span>
          <div class="result-score__value">
            {{ String(result.score).padStart(2, '0') }}<small> / {{ result.total }}</small>
          </div>
          <div class="result-score__meta">
            <span>ACCURACY <b class="numeric">{{ result.percent }}%</b></span>
            <span>DURATION <b class="numeric">{{ fmtDuration(result.duration_ms) }}</b></span>
            <span>ATTEMPT <b class="numeric">#{{ result.attempt_id }}</b></span>
          </div>
          <div style="margin-top: 18px">
            <span class="stamp stamp--pass">GRADED</span>
            <span class="stamp stamp--review" style="margin-left: 8px; color: var(--accent-ink)">
              {{ result.level.code }} RANK
            </span>
          </div>
        </div>

        <div class="result-verdict">
          <div class="label">EVALUATION / 极客评价</div>
          <div class="result-level">
            <span class="result-level__code">{{ result.level.code }}</span>
            <span>
              <span class="result-level__title">{{ result.level.title }}</span>
              <span class="result-level__en">{{ result.level.en }}</span>
            </span>
          </div>
          <blockquote>{{ result.verdict }}</blockquote>
          <p class="label" style="line-height: 1.8">{{ result.level.summary }}</p>
        </div>
      </div>

      <div class="admin-grid" style="margin-bottom: 24px">
        <section class="admin-card">
          <div class="admin-card__head"><span>RANK LADDER / 等级制度</span><span>CURRENT · {{ result.level.code }}</span></div>
          <div class="admin-card__body">
            <div class="ladder">
              <div
                v-for="level in result.ladder || ladder"
                :key="level.code"
                class="ladder__row"
                :class="{ 'is-current': level.code === result.level.code }"
              >
                <span class="ladder__code">{{ level.code }}</span>
                <span class="ladder__title">
                  {{ level.title }}
                  <small>{{ level.en }}</small>
                </span>
                <span class="ladder__score">{{ level.min_score }}–{{ level.max_score }} / 5</span>
              </div>
            </div>
          </div>
        </section>

        <section class="admin-card">
          <div class="admin-card__head"><span>ANSWER REVIEW / 作答复盘</span><span>{{ result.score }} CORRECT</span></div>
          <div class="admin-card__body" style="padding: 0">
            <div class="review-grid" style="border: 0; margin: 0; grid-template-columns: minmax(0, 1fr)">
              <div
                v-for="row in result.review"
                :key="row.id"
                class="review-card"
                style="border-right: 0; border-bottom: 1px solid var(--line)"
              >
                <div class="review-card__body">
                  <div class="row" style="justify-content: space-between; margin-bottom: 4px">
                    <span class="mono accent" style="font-size: 9px">Q{{ String(row.index).padStart(2, '0') }}</span>
                    <span class="stamp" :class="row.correct ? 'stamp--pass' : 'stamp--review'">
                      {{ row.correct ? 'PASS' : 'FAIL' }}
                    </span>
                  </div>
                  <div class="review-card__row">
                    <span>你的选择</span>
                    <b>{{ row.your_choice_label }}</b>
                  </div>
                  <div class="review-card__row">
                    <span>正确答案</span>
                    <b class="accent">{{ row.correct_label }}</b>
                  </div>
                  <div class="review-card__row">
                    <span>图片</span>
                    <b>{{ row.source_file }}</b>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div class="review-grid">
        <article v-for="row in result.review" :key="`media-${row.id}`" class="review-card">
          <div class="review-card__media">
            <img :src="mediaUrl(row.image_url)" :alt="`Q${row.index}`" />
          </div>
          <div class="review-card__body">
            <div class="row" style="justify-content: space-between; margin-bottom: 2px">
              <span class="mono accent" style="font-size: 9px">QUESTION {{ String(row.index).padStart(2, '0') }}</span>
              <span class="mono" :class="row.correct ? 'green' : 'danger'" style="font-size: 9px">
                {{ row.correct ? 'MATCH' : 'MISMATCH' }}
              </span>
            </div>
            <div class="review-card__row">
              <span>YOUR</span><b>{{ row.your_choice_label }}</b>
            </div>
            <div class="review-card__row">
              <span>ANSWER</span><b>{{ row.correct_label }}</b>
            </div>
          </div>
        </article>
      </div>

      <div class="row gap-12" style="margin-bottom: 46px; flex-wrap: wrap">
        <button class="btn btn--accent" type="button" :disabled="starting" @click="startQuiz">
          [ 再来一次 ]
        </button>
        <router-link class="btn" to="/history">[ 查看全部记录 ]</router-link>
        <router-link class="btn" to="/knowledge">[ 去知识库补课 ]</router-link>
        <button class="btn btn--ghost" type="button" @click="backToIntro">[ 返回说明页 ]</button>
      </div>
    </template>

    <div v-else class="empty" style="margin: 30px 0 46px">
      <strong>正在准备测试</strong>
      LOADING QUESTIONS…
    </div>
  </main>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api, mediaUrl } from '../../lib/api'
import { fmtClock, fmtDateTime, fmtDuration } from '../../lib/format'
import { toastError, toastOk } from '../../lib/toast'

const optionKeys = ['A', 'B', 'C', 'D']

const phase = ref('intro')
const starting = ref(false)
const submitting = ref(false)
const error = ref('')
const ladder = ref([])
const rules = ref([])
const questions = ref([])
const token = ref('')
const currentIndex = ref(0)
const answers = reactive({})
const result = ref(null)
const elapsed = ref(0)
const stats = ref(null)

let startedAt = 0
let timer = null

const currentQuestion = computed(() => questions.value[currentIndex.value] || null)
const answeredCount = computed(() => Object.keys(answers).length)

function resetTimer() {
  if (timer) window.clearInterval(timer)
  elapsed.value = 0
  startedAt = Date.now()
  timer = window.setInterval(() => {
    elapsed.value = Math.floor((Date.now() - startedAt) / 1000)
  }, 1000)
}

async function loadMeta() {
  try {
    const [meta, statsData] = await Promise.allSettled([api('/quiz/meta'), api('/quiz/stats')])
    if (meta.status === 'fulfilled') {
      ladder.value = meta.value.levels || []
      rules.value = meta.value.rules || []
    }
    if (statsData.status === 'fulfilled') stats.value = statsData.value
  } catch (err) {
    toastError(err.message || '测试元信息加载失败')
  }
}

async function startQuiz() {
  starting.value = true
  error.value = ''
  result.value = null
  questions.value = []
  currentIndex.value = 0
  Object.keys(answers).forEach((key) => delete answers[key])
  try {
    const data = await api('/quiz/start')
    token.value = data.token
    questions.value = data.questions || []
    ladder.value = data.ladder || ladder.value
    rules.value = data.rules || rules.value
    phase.value = 'playing'
    resetTimer()
  } catch (err) {
    error.value = err.message || '无法生成题目'
    toastError(error.value)
    phase.value = 'intro'
  } finally {
    starting.value = false
  }
}

function selectOption(value) {
  if (!currentQuestion.value) return
  answers[currentQuestion.value.id] = value
}

function nextQuestion() {
  if (currentIndex.value < questions.value.length - 1) currentIndex.value += 1
}

function prevQuestion() {
  if (currentIndex.value > 0) currentIndex.value -= 1
}

async function submitQuiz() {
  if (submitting.value) return
  if (answeredCount.value < questions.value.length) {
    toastError('还有题目没有作答')
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const payload = {
      token: token.value,
      answers: questions.value.map((question) => ({
        id: question.id,
        choice: answers[question.id],
      })),
      duration_ms: Math.max(0, Date.now() - startedAt),
    }
    const data = await api('/quiz/submit', { method: 'POST', body: payload })
    result.value = data
    phase.value = 'result'
    if (timer) window.clearInterval(timer)
    toastOk(`评分完成：${data.score}/${data.total} · ${data.level.code} 级`)
    try {
      const statsData = await api('/quiz/stats')
      stats.value = statsData
    } catch {
      /* 统计失败不影响成绩展示 */
    }
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } catch (err) {
    error.value = err.message || '交卷失败'
    toastError(error.value)
  } finally {
    submitting.value = false
  }
}

function backToIntro() {
  phase.value = 'intro'
  result.value = null
  questions.value = []
  Object.keys(answers).forEach((key) => delete answers[key])
  if (timer) window.clearInterval(timer)
}

onMounted(loadMeta)
onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>
