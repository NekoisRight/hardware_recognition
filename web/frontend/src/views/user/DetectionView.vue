<template>
  <div>
    <section class="hero">
      <div class="container hero-grid">
        <div>
          <span class="eyebrow">PLATE 01 · FIG. A — VISUAL INSPECTION</span>
          <h1 class="hero-title">
            高精度图像特征解析<br />
            与<em>目标检测</em>实验台
          </h1>
          <p class="hero-lede">
            把一张硬件照片送入所选模型，读取类别、置信度与区域提议框；切换 OCR / 轮廓分割观察不同视觉管线，
            或让多个 checkpoint 对同一张图投票。所有数字都来自真实推理，不做演示性伪造。
          </p>
          <div class="hero-meta">
            <span><span class="crosshair"></span> MODEL {{ activeModelMeta?.name || 'KD-MobileNetV3' }}</span>
            <span>INPUT {{ activeModelMeta?.img_size || 224 }}PX</span>
            <span>TEST ACC {{ activeModelMeta?.accuracy != null ? pct(activeModelMeta.accuracy) : '87.50%' }}</span>
            <span>LATENCY {{ activeModelMeta?.latency_ms ?? '4.3' }}MS</span>
          </div>
        </div>

        <aside class="spec-sheet">
          <div class="spec-sheet__head">
            <span>TECHNICAL SPECIFICATION</span>
            <span>REV. 2.4</span>
          </div>
          <dl class="spec-list">
            <div v-for="row in specRows" :key="row.label" class="spec-row">
              <dt>{{ row.label }}</dt>
              <dd>{{ row.value }}</dd>
            </div>
          </dl>
          <div class="spec-sheet__foot">
            <span>DEVICE CPU / FP32</span>
            <span>TEST 144 IMGS</span>
          </div>
        </aside>
      </div>
    </section>

    <main class="container">
      <div class="workbench">
        <!-- ---------------------------------------------------- 左栏 -->
        <div class="workbench__left">
          <div class="panel-head">
            <span class="panel-head__index">01</span>
            <span>INPUT · VIEWPORT</span>
            <span class="panel-head__meta">
              <span>{{ sourceLabel }}</span>
              <span>{{ resolutionText }}</span>
            </span>
          </div>

          <div class="panel-body">
            <div
              v-if="!hasMedia"
              class="dropzone"
              :class="{ 'is-dragover': dragging }"
              @click="openPicker"
              @dragover.prevent="dragging = true"
              @dragleave.prevent="dragging = false"
              @drop.prevent="handleDrop"
            >
              <CornerMarks />
              <div>
                <div class="dropzone__cross">+</div>
                <h3 class="dropzone__title">拖入一张硬件照片</h3>
                <p class="dropzone__hint">
                  DROP IMAGE HERE · JPEG / PNG / WEBP / BMP<br />
                  MAX 16 MB · MAX SIDE 4096 PX
                </p>
                <div class="dropzone__actions">
                  <button class="btn btn--accent" type="button" @click.stop="openPicker">
                    [ 选择本地图片 ]
                  </button>
                  <button
                    v-if="samples[0]"
                    class="btn"
                    type="button"
                    @click.stop="runSample(samples[0])"
                  >
                    [ 加载样本 A ]
                  </button>
                </div>
              </div>
              <span class="dropzone__corner-note">OPTIC SENSOR // INPUT BAY</span>
              <span class="dropzone__corner-note dropzone__corner-note--right">NO SIGNAL</span>
            </div>

            <div
              v-else
              class="viewport"
              @dragover.prevent="dragging = true"
              @dragleave.prevent="dragging = false"
              @drop.prevent="handleDrop"
            >
              <CornerMarks />
              <div
                ref="mediaWrap"
                class="viewport__media"
                @mousemove="onHover"
                @mouseleave="hover = null"
              >
                <video
                  v-if="cameraMode === 'browser'"
                  ref="videoEl"
                  autoplay
                  muted
                  playsinline
                ></video>
                <img
                  v-else-if="cameraMode === 'server'"
                  :src="serverFrameUrl"
                  alt="服务端摄像头画面"
                  @load="onMediaLoad"
                />
                <img v-else :src="displayUrl" alt="待识别硬件图像" @load="onMediaLoad" />
                <OverlayBoxes :result="result" :threshold="threshold" :mode="mode" />
              </div>
              <div class="viewport__scan"></div>
              <div class="viewport__badge">LIVE VIEWPORT · {{ modeMeta.en }}</div>
              <div
                class="viewport__badge viewport__badge--right"
                :class="{ 'viewport__badge--accent': cameraActive }"
              >
                {{ cameraActive ? 'CAM / STREAM' : 'FRAME / FROZEN' }}
              </div>
              <div v-if="loading" class="scan-screen">
                <span>ANALYSING · 推理中…</span>
              </div>
            </div>

            <input
              ref="fileInput"
              type="file"
              accept="image/jpeg,image/png,image/webp,image/bmp"
              hidden
              @change="onFileChange"
            />

            <div class="ruler">
              <span>X: <b>{{ hoverX }}</b></span>
              <span>Y: <b>{{ hoverY }}</b></span>
              <span>RES: <b>{{ resolutionText }}</b></span>
              <span class="ruler__right">
                <span>INFER: <b>{{ result?.latency_ms != null ? `${result.latency_ms.toFixed(1)} ms` : '—' }}</b></span>
                <span>THRESHOLD: <b>{{ threshold.toFixed(2) }}</b></span>
              </span>
            </div>

            <div class="samples">
              <button
                v-for="row in samples"
                :key="row.id"
                class="sample-btn"
                :class="{ 'is-active': activeSample === row.id }"
                type="button"
                :disabled="cameraActive"
                @click="runSample(row)"
              >
                <span class="sample-btn__id">[ 样本 {{ row.id }} ]</span>
                <span class="sample-btn__title">{{ row.title }}</span>
                <span class="sample-btn__meta">{{ row.class }} · {{ row.source_file }}</span>
              </button>
              <button
                v-if="!samples.length"
                class="sample-btn"
                type="button"
                @click="openPicker"
              >
                <span class="sample-btn__id">[ 样本 ]</span>
                <span class="sample-btn__title">样本未生成</span>
                <span class="sample-btn__meta">RUN prepare_assets.py</span>
              </button>
            </div>

            <div class="camera-bar">
              <button
                class="btn btn--sm"
                type="button"
                :disabled="cameraStarting"
                @click="cameraMode === 'browser' ? stopCamera() : startBrowserCamera()"
              >
                {{ cameraMode === 'browser' ? '[ 关闭浏览器摄像头 ]' : '[ 浏览器摄像头 ]' }}
              </button>
              <button
                class="btn btn--sm"
                type="button"
                :disabled="cameraStarting"
                @click="cameraMode === 'server' ? stopCamera() : startServerCamera()"
              >
                {{ cameraMode === 'server' ? '[ 关闭服务端摄像头 ]' : '[ 服务端摄像头 ]' }}
              </button>
              <button
                v-if="cameraActive"
                class="btn btn--sm"
                type="button"
                @click="captureNow"
              >
                [ 立即抓帧 ]
              </button>
              <div class="camera-bar__status">
                <span><i class="dot" :class="cameraActive ? 'dot--live' : 'dot--off'"></i> {{ cameraStatusText }}</span>
                <span v-if="cameraActive">LAT <b>{{ liveLatencyText }}</b></span>
                <span v-if="cameraActive">FRAME <b>{{ String(liveFrames).padStart(3, '0') }}</b></span>
              </div>
            </div>

            <div class="session-log">
              <div class="session-log__head">
                <span>SESSION LOG · 本次会话</span>
                <span>{{ String(logs.length).padStart(2, '0') }} EVENTS</span>
              </div>
              <div ref="logEl" class="session-log__body">
                <div v-if="!logs.length" class="session-log__empty">
                  // WAITING FOR INPUT — 所有推理动作会记录在这里
                </div>
                <div v-for="row in logs" :key="row.id" class="session-log__line">
                  <span class="session-log__time">{{ row.time }}</span>
                  <span class="session-log__text">{{ row.text }}</span>
                </div>
              </div>
            </div>

            <div class="frame-meta">
              <div class="frame-meta__head">
                <span>FRAME METADATA · 当前帧</span>
                <span>{{ result ? 'SERIALIZED' : 'NO DATA' }}</span>
              </div>
              <div class="frame-meta__grid">
                <div class="frame-meta__row">
                  <span>FILE</span><b>{{ result?.filename || '—' }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>FORMAT</span><b>{{ result?.image?.format || '—' }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>FILE SIZE</span><b>{{ result?.image?.size_human || '—' }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>RESOLUTION</span><b>{{ resolutionText }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>MODEL INPUT</span>
                  <b>{{ activeModelMeta?.img_size || 224 }} × {{ activeModelMeta?.img_size || 224 }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>SOURCE</span><b>{{ sourceLabel }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>DETECTIONS</span><b>{{ totalCount }}</b>
                </div>
                <div class="frame-meta__row">
                  <span>LATENCY</span>
                  <b>{{ result?.latency_ms != null ? `${result.latency_ms.toFixed(1)} ms` : '—' }}</b>
                </div>
              </div>
            </div>

            <div v-if="error" class="notice notice--error" style="margin-top: 10px">
              {{ error }}
            </div>
          </div>
        </div>

        <!-- ---------------------------------------------------- 右栏 -->
        <div class="workbench__right">
          <div class="panel-head">
            <span class="panel-head__index">02</span>
            <span>PARAMETERS · OUTPUT</span>
            <span class="panel-head__meta"><span>CONF-FILTER</span><span>RAW JSON</span></span>
          </div>

          <div class="control-block">
            <div class="control-title">
              <span>识别模型 / MODEL SELECT</span>
              <b>{{ activeModelMeta?.arch || '—' }}</b>
            </div>
            <select
              v-model="selectedModelKey"
              class="select"
              :disabled="!modelOptions.length"
              @change="onModelChange"
            >
              <option v-for="row in modelOptions" :key="row.key" :value="row.key">
                {{ row.name }} · {{ row.img_size }}px ·
                {{ row.metrics?.accuracy != null ? pct(row.metrics.accuracy, 2) : '未评估' }}
              </option>
            </select>
            <div class="label" style="margin-top: 8px; line-height: 1.7">
              {{ activeModelMeta?.note || '当前部署模型；模型管理与部署切换见后台「模型管理」' }}
            </div>
          </div>

          <div class="control-block">
            <div class="control-title">
              <span>识别模式 / INFERENCE MODE</span>
              <b>{{ modeMeta.en }}</b>
            </div>
            <div class="mode-grid">
              <button
                v-for="item in modes"
                :key="item.value"
                class="mode-btn"
                :class="{ 'is-active': mode === item.value }"
                type="button"
                @click="setMode(item.value)"
              >
                <span class="mode-btn__cn">{{ item.cn }}</span>
                <span class="mode-btn__en">{{ item.en }}</span>
              </button>
            </div>
          </div>

          <div class="control-block">
            <div class="threshold-head">
              <div>
                <div class="control-title" style="margin-bottom: 2px">
                  <span>CONFIDENCE THRESHOLD</span>
                </div>
                <div class="threshold-value">
                  {{ threshold.toFixed(2) }}<small>MIN</small>
                </div>
              </div>
              <div class="label" style="text-align: right; line-height: 1.7">
                <template v-if="!thresholdApplies">
                  N/A · {{ mode === 'compare' ? 'CONSENSUS MODE' : 'SEGMENT MODE' }}<br />
                  THRESHOLD IGNORED
                </template>
                <template v-else>
                  {{ visibleCount }} / {{ totalCount }} OBJECTS<br />
                  PASS ≥ {{ threshold.toFixed(2) }}
                </template>
              </div>
            </div>
            <input
              v-model.number="threshold"
              class="slider"
              type="range"
              min="0.05"
              max="0.99"
              step="0.01"
              :disabled="!thresholdApplies"
              aria-label="置信度阈值"
            />
            <div class="slider-ticks">
              <span>0.05</span>
              <span>0.25</span>
              <span>0.50</span>
              <span>0.75</span>
              <span>0.99</span>
            </div>
          </div>

          <div v-if="result && mode === 'detect' && result.primary" class="control-block">
            <div class="primary">
              <div class="primary__row">
                <div>
                  <div class="label">PRIMARY INFERENCE / 主判定</div>
                  <h3 class="primary__class">
                    {{ result.primary.class }}
                    <small>{{ result.primary.label }}</small>
                  </h3>
                </div>
                <div class="primary__conf">
                  {{ result.primary.confidence_pct.toFixed(1) }}<span style="font-size: 14px">%</span>
                  <small>CONFIDENCE</small>
                </div>
              </div>
              <div class="primary__foot">
                <span class="stamp" :class="primaryPass ? 'stamp--pass' : 'stamp--review'">
                  {{ primaryPass ? 'MATCH' : 'REVIEW' }}
                </span>
                <span>CLASS <b>{{ result.primary.class }}</b></span>
                <span>INFER <b>{{ result.inference_ms?.toFixed(1) }} ms</b></span>
                <span>TOTAL <b>{{ result.latency_ms?.toFixed(1) }} ms</b></span>
                <span>ECE <b>{{ activeModelMeta?.ece != null ? Number(activeModelMeta.ece).toFixed(3) : '—' }}</b></span>
              </div>
            </div>
          </div>

          <div v-if="result && mode === 'compare'" class="control-block">
            <div class="primary">
              <div class="primary__row">
                <div>
                  <div class="label">ENSEMBLE CONSENSUS / 模型共识</div>
                  <h3 class="primary__class">
                    {{ result.consensus?.class || '—' }}
                    <small>{{ classLabel(result.consensus?.class) }}</small>
                  </h3>
                </div>
                <div class="primary__conf">
                  {{ result.consensus?.agreement || 0 }}<span style="font-size: 14px">/{{ result.consensus?.total || 0 }}</span>
                  <small>MODEL VOTES</small>
                </div>
              </div>
              <div class="primary__foot">
                <span class="stamp stamp--pass">CONSENSUS</span>
                <span>{{ result.models?.length || 0 }} CHECKPOINTS · REAL INFERENCE</span>
                <span>TOTAL <b>{{ result.latency_ms?.toFixed(1) }} ms</b></span>
              </div>
            </div>
          </div>

          <div v-if="result && (mode === 'ocr' || mode === 'segment')" class="control-block">
            <div class="notice">
              <template v-if="mode === 'ocr'">
                {{ result.ocr_engine?.message || 'OCR 引擎未部署，仅输出文本候选区域。' }}
              </template>
              <template v-else>
                轮廓分割基于 Otsu 阈值 + 形态学 + 多边形逼近，不是语义分割网络；亮色多边形为候选主体区域。
              </template>
            </div>
          </div>

          <div class="control-block">
            <div class="control-title">
              <span>识别结果数据表 / RESULT TABLE</span>
              <b>{{ result ? result.mode_label.split('//')[0].trim() : 'IDLE' }}</b>
            </div>
            <template v-if="result && mode === 'compare'">
              <CompareTable :result="result" :deployed-key="result.deployed_key" />
            </template>
            <template v-else-if="result && mode !== 'compare'">
              <ResultTable :result="result" :threshold="threshold" :mode="mode" />
              <div
                v-if="totalCount && !visibleCount"
                class="notice"
                style="margin-top: 8px"
              >
                当前阈值 {{ threshold.toFixed(2) }} 过滤了全部识别框，主判定仍保留。
                将阈值下调到识别框置信度以下即可查看 REVIEW 结果与边界框。
              </div>
            </template>
            <div v-else class="empty">
              <strong>等待输入</strong>
              上传图片、点击样本或开启摄像头，开始一次推理
            </div>
          </div>

          <div v-if="distribution.length" class="control-block">
            <div class="control-title">
              <span>CLASS PROBABILITY / 类别分布</span>
              <b>SOFTMAX</b>
            </div>
            <div class="dist-row" v-for="row in distribution" :key="row.class">
              <span class="dist-row__name">{{ row.class }}</span>
              <span class="dist-row__bar">
                <span
                  class="dist-row__fill"
                  :class="{ 'is-top': row.class === result?.primary?.class }"
                  :style="{ width: `${Math.max(1, row.prob * 100)}%` }"
                ></span>
              </span>
              <span class="dist-row__value" :class="{ 'is-top': row.class === result?.primary?.class }">
                {{ row.confidence_pct.toFixed(2) }}%
              </span>
            </div>
          </div>

          <div v-if="result?.knowledge" class="control-block">
            <div class="control-title">
              <span>HARDWARE WIKI / 当前硬件简述</span>
              <b>{{ result.knowledge.entry_count }} ENTRIES</b>
            </div>
            <KnowledgeBrief :brief="result.knowledge" />
          </div>

          <div class="control-block">
            <div class="control-title">
              <span>RAW OUTPUT</span>
              <b>{{ result ? 'SERIALIZED' : 'EMPTY' }}</b>
            </div>
            <RawJson :data="result" />
          </div>
        </div>
      </div>

      <!-- 五类硬件速查 -->
      <section style="margin-bottom: 46px">
        <div class="panel-head" style="border: 1px solid var(--line); border-bottom: 0">
          <span class="panel-head__index">03</span>
          <span>HARDWARE ARCHIVE · 五类硬件速查</span>
          <span class="panel-head__meta"><router-link class="link-invert" to="/knowledge">[ 打开完整档案 ]</router-link></span>
        </div>
        <div class="archive-strip">
          <router-link
            v-for="row in knowledgeClasses"
            :key="row.name"
            class="archive-cell"
            :to="`/knowledge?class=${encodeURIComponent(row.name)}`"
          >
            <span class="archive-cell__thumb">
              <img :src="mediaUrl(row.thumb)" :alt="row.label" />
              <span class="archive-cell__tag">{{ row.name }}</span>
            </span>
            <span class="archive-cell__body">
              <span class="archive-cell__title">{{ row.label }}</span>
              <span class="archive-cell__tagline">{{ row.tagline }}</span>
              <span class="archive-cell__meta">{{ row.entry_count }} WIKI ENTRIES · 点击查阅</span>
            </span>
          </router-link>
        </div>
      </section>
    </main>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import CompareTable from '../../components/CompareTable.vue'
import CornerMarks from '../../components/CornerMarks.vue'
import KnowledgeBrief from '../../components/KnowledgeBrief.vue'
import OverlayBoxes from '../../components/OverlayBoxes.vue'
import RawJson from '../../components/RawJson.vue'
import ResultTable from '../../components/ResultTable.vue'
import { api, apiBlob, mediaUrl, postFrame } from '../../lib/api'
import {
  classLabel,
  fmtBytes,
  MODE_META,
  pct,
} from '../../lib/format'
import { toastError, toastOk } from '../../lib/toast'

const modes = MODE_META

const mode = ref('detect')
const threshold = ref(0.75)
const result = ref(null)
const loading = ref(false)
const error = ref('')
const samples = ref([])
const modelInfo = ref(null)
const selectedModelKey = ref('')
const modelOptions = computed(() => (modelInfo.value?.models || []).filter((row) => row.exists))
const activeModelMeta = computed(
  () =>
    modelOptions.value.find((row) => row.key === selectedModelKey.value) ||
    modelInfo.value?.model ||
    null,
)
const knowledgeClasses = ref([])
const activeSample = ref('')
const source = ref('idle')
const dragging = ref(false)
const uploadedFile = ref(null)
const previewUrl = ref('')
const displayUrl = ref('')
const naturalSize = ref({ width: 0, height: 0 })
const hover = ref(null)
const logs = ref([])
const logEl = ref(null)

const fileInput = ref(null)
const mediaWrap = ref(null)
const videoEl = ref(null)

const cameraMode = ref(null)
const cameraStatus = ref('')
const serverFrameUrl = ref('')
const liveFrames = ref(0)
const liveLatency = ref(0)
const cameraStarting = ref(false)

let cameraTimer = null
let browserStream = null
let requestSeq = 0
let cameraErrorStreak = 0

const modeMeta = computed(() => modes.find((item) => item.value === mode.value) || modes[0])
const hasMedia = computed(() => Boolean(displayUrl.value || cameraMode.value))
const cameraActive = computed(() => Boolean(cameraMode.value))
const distribution = computed(() => (mode.value === 'detect' ? result.value?.distribution || [] : []))
const thresholdApplies = computed(() => mode.value !== 'compare' && mode.value !== 'segment')
const totalCount = computed(() => (result.value?.detections || []).length)
const visibleCount = computed(() => {
  if (!thresholdApplies.value) return totalCount.value
  return (result.value?.detections || []).filter((row) => {
    const conf = row.confidence
    return conf === null || conf === undefined || Number(conf) >= threshold.value
  }).length
})
const primaryPass = computed(() => {
  const conf = result.value?.primary?.confidence
  return conf != null && Number(conf) >= threshold.value
})

const defaultPoint = computed(() => {
  const bbox = result.value?.detections?.[0]?.bbox
  if (Array.isArray(bbox) && bbox.length === 4) {
    return { x: (bbox[0] + bbox[2]) / 2, y: (bbox[1] + bbox[3]) / 2 }
  }
  const image = result.value?.image
  if (image?.width && image?.height) {
    return { x: image.width / 2, y: image.height / 2 }
  }
  return null
})

const hoverX = computed(() => {
  const point = hover.value || defaultPoint.value
  return point ? `${String(Math.round(point.x)).padStart(4, '0')}px` : '----'
})
const hoverY = computed(() => {
  const point = hover.value || defaultPoint.value
  return point ? `${String(Math.round(point.y)).padStart(3, '0')}px` : '---'
})

const resolutionText = computed(() => {
  const image = result.value?.image
  const width = image?.width || naturalSize.value.width
  const height = image?.height || naturalSize.value.height
  return width && height ? `${width}×${height}` : '—×—'
})

const sourceLabel = computed(() => {
  if (cameraMode.value === 'browser') return 'CAMERA/BROWSER'
  if (cameraMode.value === 'server') return 'CAMERA/SERVER'
  if (activeSample.value) return `SAMPLE ${activeSample.value}`
  if (uploadedFile.value) return 'UPLOAD'
  return 'IDLE'
})

const cameraStatusText = computed(() => {
  if (cameraMode.value === 'browser') return cameraStatus.value || 'BROWSER STREAM'
  if (cameraMode.value === 'server') return cameraStatus.value || 'SERVER CAMERA'
  return 'CAMERA OFF'
})

const liveLatencyText = computed(() =>
  liveLatency.value ? `${Number(liveLatency.value).toFixed(0)} ms` : '—',
)

const specRows = computed(() => {
  const model = activeModelMeta.value
  return [
    { label: 'SUPPORTED FORMAT', value: 'JPEG / PNG / WEBP / BMP' },
    { label: 'MAX RESOLUTION', value: '4096 PX (SIDE)' },
    { label: 'MAX UPLOAD', value: '16 MB' },
    { label: 'PRECISION MODE', value: 'FP32 · CPU' },
    { label: 'ENGINE', value: model?.name || 'KD-MobileNetV3-Small' },
    { label: 'INPUT SIZE', value: `${model?.img_size || 224} × ${model?.img_size || 224}` },
    {
      label: 'TEST ACCURACY',
      value: model?.accuracy != null ? pct(model.accuracy, 2) : '87.50%',
    },
    { label: 'PARAMETERS', value: model?.params_human || '1.52M' },
  ]
})

function pushLog(text) {
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  const time = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
  logs.value.push({ id: `${Date.now()}-${Math.random()}`, time, text })
  if (logs.value.length > 40) logs.value.splice(0, logs.value.length - 40)
  nextTick(() => {
    if (logEl.value) logEl.value.scrollTop = logEl.value.scrollHeight
  })
}

function openPicker() {
  fileInput.value?.click()
}

function onFileChange(event) {
  const file = event.target.files?.[0]
  if (file) handleFile(file)
  event.target.value = ''
}

function handleDrop(event) {
  dragging.value = false
  const file = event.dataTransfer?.files?.[0]
  if (file) handleFile(file)
}

function validateFile(file) {
  if (!file.type.startsWith('image/')) {
    toastError('只支持图片文件（JPEG / PNG / WEBP / BMP）')
    return false
  }
  if (file.size > 16 * 1024 * 1024) {
    toastError(`文件过大（${fmtBytes(file.size)}），上限 16 MB`)
    return false
  }
  return true
}

async function handleFile(file) {
  if (!validateFile(file)) return
  if (cameraActive.value) await stopCamera(true)
  activeSample.value = ''
  uploadedFile.value = file
  source.value = 'upload'
  result.value = null
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  previewUrl.value = URL.createObjectURL(file)
  displayUrl.value = previewUrl.value
  naturalSize.value = { width: 0, height: 0 }
  pushLog(`UPLOAD · ${file.name || 'image'} · ${fmtBytes(file.size)} · MODE/${modeMeta.value.cn}`)
  await predictUpload(file)
}

async function predictUpload(file) {
  const form = new FormData()
  form.append('file', file, file.name || 'upload.jpg')
  form.append('mode', mode.value)
  form.append('model_key', selectedModelKey.value)
  await runRequest(() => api('/predict', { method: 'POST', body: form }), 'upload')
}

async function runSample(row) {
  if (!row) return
  if (cameraActive.value) await stopCamera(true)
  activeSample.value = row.id
  source.value = 'sample'
  uploadedFile.value = null
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = ''
  }
  displayUrl.value = mediaUrl(row.url)
  naturalSize.value = { width: 0, height: 0 }
  result.value = null
  pushLog(`LOAD SAMPLE ${row.id} · ${row.class} · MODE/${modeMeta.value.cn}`)
  await runRequest(
    () =>
      api('/predict/sample', {
        method: 'POST',
        body: {
          sample_id: row.id,
          mode: mode.value,
          model_key: selectedModelKey.value,
        },
      }),
    'sample',
  )
}

async function runRequest(factory, kind) {
  const seq = ++requestSeq
  loading.value = true
  error.value = ''
  try {
    const data = await factory()
    if (seq !== requestSeq) return
    result.value = data
    if (data?.image?.width) {
      naturalSize.value = { width: data.image.width, height: data.image.height }
    }
    const objects = (data.detections || []).length
    if (data.mode === 'compare') {
      pushLog(
        `COMPARE · consensus ${data.consensus?.class || '—'} ` +
          `${data.consensus?.agreement || 0}/${data.consensus?.total || 0} · ` +
          `${Number(data.latency_ms || 0).toFixed(1)}ms`,
      )
    } else if (data.primary) {
      pushLog(
        `${data.mode.toUpperCase()} · ${data.primary.class} ` +
          `${Number(data.primary.confidence_pct).toFixed(1)}% · ` +
          `${objects} OBJ · ${Number(data.latency_ms || 0).toFixed(1)}ms`,
      )
    } else {
      pushLog(
        `${data.mode.toUpperCase()} · ${objects} REGIONS · ` +
          `${Number(data.latency_ms || 0).toFixed(1)}ms`,
      )
    }
    if (kind === 'upload') await nextTick()
  } catch (err) {
    if (seq !== requestSeq) return
    error.value = err.message || '识别失败'
    pushLog(`ERROR · ${error.value}`)
    toastError(error.value)
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

async function setMode(next) {
  if (next === mode.value) return
  mode.value = next
  pushLog(`MODE → ${modeMeta.value.cn} / ${modeMeta.value.en}`)
  if (activeSample.value) {
    const row = samples.value.find((item) => item.id === activeSample.value)
    if (row) await runSample(row)
  } else if (uploadedFile.value) {
    await predictUpload(uploadedFile.value)
  } else if (cameraActive.value) {
    toastOk(`摄像头下一帧将使用「${modeMeta.value.cn}」模式`)
  }
}

async function onModelChange() {
  const meta = activeModelMeta.value
  pushLog(`MODEL → ${meta?.name || selectedModelKey.value} · ${meta?.arch || '—'} · ${meta?.img_size || '—'}px`)
  if (activeSample.value) {
    const row = samples.value.find((item) => item.id === activeSample.value)
    if (row) await runSample(row)
  } else if (uploadedFile.value) {
    await predictUpload(uploadedFile.value)
  } else if (cameraActive.value) {
    toastOk(`摄像头下一帧将使用「${meta?.name || selectedModelKey.value}」模型`)
  }
}

function onMediaLoad(event) {
  const el = event.target
  if (el?.naturalWidth) {
    naturalSize.value = { width: el.naturalWidth, height: el.naturalHeight }
  }
}

function onHover(event) {
  const wrap = mediaWrap.value
  if (!wrap) return
  const rect = wrap.getBoundingClientRect()
  if (!rect.width || !rect.height) return
  const width = result.value?.image?.width || naturalSize.value.width || rect.width
  const height = result.value?.image?.height || naturalSize.value.height || rect.height
  const x = Math.min(Math.max((event.clientX - rect.left) / rect.width, 0), 1) * width
  const y = Math.min(Math.max((event.clientY - rect.top) / rect.height, 0), 1) * height
  hover.value = { x, y }
}

/* ------------------------------------------------------------- 摄像头 */
async function startBrowserCamera() {
  cameraStarting.value = true
  error.value = ''
  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('当前浏览器不支持摄像头 API（需 localhost 或 HTTPS）')
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    })
    browserStream = stream
    cameraMode.value = 'browser'
    cameraStatus.value = 'BROWSER STREAM · STARTING'
    liveFrames.value = 0
    activeSample.value = ''
    uploadedFile.value = null
    source.value = 'camera'
    result.value = null
    if (previewUrl.value) {
      URL.revokeObjectURL(previewUrl.value)
      previewUrl.value = ''
    }
    displayUrl.value = ''
    await nextTick()
    if (videoEl.value) {
      videoEl.value.srcObject = stream
      await videoEl.value.play().catch(() => {})
      const settings = stream.getVideoTracks()[0]?.getSettings() || {}
      cameraStatus.value = `BROWSER · ${settings.width || '?'}×${settings.height || '?'}`
    }
    pushLog(`CAMERA/BROWSER OPEN · ${cameraStatus.value}`)
    toastOk('浏览器摄像头已开启，正在按约 1 FPS 抓帧识别')
    scheduleCamera(400)
  } catch (err) {
    browserStream = null
    cameraMode.value = null
    cameraStatus.value = ''
    const message =
      err?.name === 'NotAllowedError'
        ? '浏览器摄像头授权被拒绝；可改用「服务端摄像头」，或在地址栏允许摄像头权限。'
        : err?.message || '无法开启浏览器摄像头'
    error.value = message
    pushLog(`ERROR · ${message}`)
    toastError(message)
  } finally {
    cameraStarting.value = false
  }
}

async function startServerCamera() {
  cameraStarting.value = true
  error.value = ''
  try {
    if (browserStream) {
      browserStream.getTracks().forEach((track) => track.stop())
      browserStream = null
    }
    if (videoEl.value) videoEl.value.srcObject = null
    const status = await api('/camera/open', { method: 'POST' })
    cameraMode.value = 'server'
    cameraStatus.value = `SERVER · ${status.backend || 'OPEN'}`.toUpperCase()
    liveFrames.value = 0
    activeSample.value = ''
    uploadedFile.value = null
    source.value = 'camera'
    result.value = null
    if (previewUrl.value) {
      URL.revokeObjectURL(previewUrl.value)
      previewUrl.value = ''
    }
    displayUrl.value = ''
    pushLog(`CAMERA/SERVER OPEN · ${status.backend || 'OPEN'}`)
    toastOk('服务端摄像头已开启（OpenCV 读取本机设备）')
    scheduleCamera(250)
  } catch (err) {
    cameraMode.value = null
    cameraStatus.value = ''
    const message = `${err.message || '无法开启服务端摄像头'}；请确认本机摄像头未被其他程序占用。`
    error.value = message
    pushLog(`ERROR · ${message}`)
    toastError(message)
  } finally {
    cameraStarting.value = false
  }
}

async function stopCamera(silent = false) {
  if (cameraTimer) {
    window.clearTimeout(cameraTimer)
    cameraTimer = null
  }
  if (browserStream) {
    browserStream.getTracks().forEach((track) => track.stop())
    browserStream = null
  }
  if (videoEl.value) videoEl.value.srcObject = null
  const wasServer = cameraMode.value === 'server'
  cameraMode.value = null
  cameraStatus.value = ''
  cameraErrorStreak = 0
  if (serverFrameUrl.value) {
    URL.revokeObjectURL(serverFrameUrl.value)
    serverFrameUrl.value = ''
  }
  if (wasServer) {
    try {
      await api('/camera/close', { method: 'POST' })
    } catch {
      /* 关闭失败不阻塞界面 */
    }
  }
  if (source.value === 'camera') source.value = 'idle'
  if (!silent) toastOk('摄像头已关闭')
  pushLog('CAMERA CLOSED · STREAM RELEASED')
}

function scheduleCamera(delay) {
  if (!cameraMode.value) return
  if (cameraTimer) window.clearTimeout(cameraTimer)
  cameraTimer = window.setTimeout(cameraTick, delay)
}

async function captureBlob() {
  if (cameraMode.value === 'browser') {
    const video = videoEl.value
    if (!video || !video.videoWidth) throw new Error('摄像头画面尚未就绪')
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.86))
    if (!blob) throw new Error('抓帧失败')
    return blob
  }
  const blob = await apiBlob('/camera/frame', { t: Date.now() })
  if (serverFrameUrl.value) URL.revokeObjectURL(serverFrameUrl.value)
  serverFrameUrl.value = URL.createObjectURL(blob)
  return blob
}

async function cameraTick() {
  if (!cameraMode.value) return
  try {
    const blob = await captureBlob()
    const data = await postFrame(blob, mode.value, selectedModelKey.value)
    if (!cameraMode.value) return
    result.value = data
    liveFrames.value += 1
    liveLatency.value = Number(data.latency_ms) || 0
    cameraErrorStreak = 0
    error.value = ''
  } catch (err) {
    cameraErrorStreak += 1
    error.value = err.message || '摄像头识别失败'
    if (cameraErrorStreak === 1) pushLog(`CAMERA ERROR · ${error.value}`)
    if (cameraErrorStreak >= 3) {
      toastError('连续 3 次抓帧失败，已自动停止摄像头')
      await stopCamera(true)
      return
    }
  } finally {
    scheduleCamera(900)
  }
}

function captureNow() {
  if (!cameraMode.value) return
  if (cameraTimer) {
    window.clearTimeout(cameraTimer)
    cameraTimer = null
  }
  cameraTick()
}

/* ------------------------------------------------------------- 初始化 */
async function loadMetadata() {
  const [info, sampleData, knowledge] = await Promise.allSettled([
    api('/model/info'),
    api('/samples'),
    api('/knowledge'),
  ])
  if (info.status === 'fulfilled') {
    modelInfo.value = info.value
    const model = info.value?.model || {}
    selectedModelKey.value = info.value?.deployed_key || model.key || ''
    pushLog(
      `ENGINE READY · ${model.name || 'KD-MobileNetV3-Small'} · ` +
        `${model.img_size || 224}px · ${model.params_human || '1.52M'} · CPU · ` +
        `${(info.value?.models || []).length} MODELS`,
    )
  }
  if (sampleData.status === 'fulfilled') samples.value = sampleData.value.samples || []
  if (knowledge.status === 'fulfilled') knowledgeClasses.value = knowledge.value.classes || []
  if (info.status === 'rejected') {
    error.value = info.reason?.message || '无法读取模型信息'
    pushLog(`ERROR · ${error.value}`)
    toastError(error.value)
  }
}

onMounted(async () => {
  await loadMetadata()
  if (samples.value.length) {
    await runSample(samples.value[0])
  }
})

onBeforeUnmount(() => {
  if (cameraTimer) window.clearTimeout(cameraTimer)
  if (browserStream) browserStream.getTracks().forEach((track) => track.stop())
  if (cameraMode.value === 'server') {
    api('/camera/close', { method: 'POST' }).catch(() => {})
  }
  if (serverFrameUrl.value) URL.revokeObjectURL(serverFrameUrl.value)
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
})
</script>
