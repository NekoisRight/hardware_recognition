<template>
  <main class="container">
    <div class="page-head">
      <div>
        <span class="eyebrow">ADMIN SECTION 04 · MODEL REGISTRY</span>
        <h1 class="page-title">模型<em>管理</em></h1>
        <p class="page-sub">
          统一管理识别系统可用的全部 checkpoint：基础卷积神经网络、蒸馏模型、AlexNet 与原有模型。
          可切换部署模型、启用/停用、上传新模型并校验结构与类别，删除仅限管理员上传的模型。
        </p>
      </div>
      <div class="row gap-8" style="flex-wrap: wrap">
        <button class="btn btn--accent" type="button" @click="openUpload">[ 上传模型 ]</button>
        <button class="btn" type="button" :disabled="loading" @click="load">
          {{ loading ? '刷新中…' : '[ 刷新 ]' }}
        </button>
        <button class="btn" type="button" :disabled="reloading" @click="reloadRegistry">
          {{ reloading ? '重载中…' : '[ 重载注册表 ]' }}
        </button>
      </div>
    </div>

    <div class="kpi-grid" style="margin-top: 18px">
      <div class="kpi">
        <div class="kpi__label">MODELS / 模型总数</div>
        <div class="kpi__value">{{ summary.total ?? '—' }}</div>
        <div class="kpi__foot">注册表 models/model_registry.json</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">ENABLED / 已启用</div>
        <div class="kpi__value">{{ summary.enabled ?? '—' }}</div>
        <div class="kpi__foot">停用模型不参与识别与对比</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">DEPLOYED / 当前部署</div>
        <div class="kpi__value" style="font-size: 20px">
          {{ summary.deployed?.name || '—' }}
        </div>
        <div class="kpi__foot mono">{{ summary.deployed_key || '—' }}</div>
      </div>
      <div class="kpi">
        <div class="kpi__label">TEST ACCURACY / 部署模型准确率</div>
        <div class="kpi__value">
          {{ deployedAccuracy != null ? pct(deployedAccuracy, 2) : '—' }}
        </div>
        <div class="kpi__foot">清洗后无泄漏测试集</div>
      </div>
    </div>

    <div class="toolbar" style="border-top: 1px solid var(--line); margin-top: 18px">
      <div class="field" style="min-width: 220px">
        <span class="label">SEARCH / 搜索模型</span>
        <input v-model.trim="query" class="input" type="search" placeholder="key / 名称 / 架构" />
      </div>
      <span class="spacer"></span>
      <span class="label">TOTAL {{ filteredModels.length }} MODELS</span>
    </div>

    <div class="table-panel" style="border-top: 0; margin-top: 0">
      <div class="table-panel__head">
        <span>MODEL REGISTRY · 识别系统模型清单</span>
        <span class="spacer"></span>
        <span class="label">DEPLOYED KEY: {{ summary.deployed_key || '—' }}</span>
      </div>

      <div class="table-scroll" style="border: 0">
        <table class="data-table">
          <thead>
            <tr>
              <th>KEY</th>
              <th>名称</th>
              <th>架构</th>
              <th class="num">输入</th>
              <th class="num">参数量</th>
              <th class="num">测试准确率</th>
              <th class="num">文件</th>
              <th>来源</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in filteredModels" :key="row.key">
              <td class="cell-id mono">{{ row.key }}</td>
              <td class="cell-class">
                {{ row.name }}
                <div class="label" style="font-size: 8px; margin-top: 2px">{{ row.label }}</div>
              </td>
              <td><span class="mono" style="font-size: 10px">{{ row.arch }}</span></td>
              <td class="num">{{ row.img_size }}px</td>
              <td class="num">{{ paramsText(row) }}</td>
              <td class="num">{{ row.metrics?.accuracy != null ? pct(row.metrics.accuracy, 2) : '—' }}</td>
              <td class="num">{{ row.size_human }}</td>
              <td>
                <span class="tag" :class="row.built_in ? 'tag--accent' : ''">
                  {{ row.built_in ? 'BUILT-IN' : 'UPLOAD' }}
                </span>
              </td>
              <td>
                <span v-if="row.deployed" class="status-chip">DEPLOYED</span>
                <span v-else-if="!row.exists" class="status-chip status-chip--off">MISSING</span>
                <span v-else-if="!row.enabled" class="status-chip status-chip--off">DISABLED</span>
                <span v-else class="mono green" style="font-size: 10px">ACTIVE</span>
              </td>
              <td style="white-space: nowrap">
                <button
                  class="btn btn--sm btn--accent"
                  type="button"
                  :disabled="row.deployed || !row.exists || !row.enabled || busyKey === row.key"
                  @click="askDeploy(row)"
                >
                  [ 部署 ]
                </button>
                <button class="btn btn--sm" type="button" style="margin-left: 4px" @click="openDetail(row)">
                  [ 详情 ]
                </button>
                <button
                  class="btn btn--sm"
                  type="button"
                  style="margin-left: 4px"
                  :disabled="row.deployed || busyKey === row.key"
                  @click="toggleModel(row)"
                >
                  {{ row.enabled ? '[ 停用 ]' : '[ 启用 ]' }}
                </button>
                <button
                  class="btn btn--sm"
                  type="button"
                  style="margin-left: 4px"
                  :disabled="row.built_in || row.deployed || busyKey === row.key"
                  @click="askDelete(row)"
                >
                  [ 删除 ]
                </button>
              </td>
            </tr>
            <tr v-if="!filteredModels.length">
              <td colspan="10"><div class="table-empty">没有匹配的模型</div></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="table-panel__foot">
        <span>内置模型可部署 / 启停；上传模型可删除（部署中除外）</span>
        <span class="label">REGISTRY UPDATED: {{ summary.generated_at ? summary.generated_at.slice(0, 19).replace('T', ' ') : '—' }}</span>
      </div>
    </div>

    <!-- 部署确认 -->
    <ModalDialog v-if="deployTarget" title="CONFIRM DEPLOY / 切换部署模型" @close="deployTarget = null">
      <p class="page-sub" style="margin-top: 0">
        将部署模型切换为 <b>{{ deployTarget.name }}</b>（{{ deployTarget.key }}）。
        切换后识别页默认使用该模型；原模型文件保持不变，可随时切回。
      </p>
      <div class="notice">
        输入 {{ deployTarget.img_size }}px · 架构 {{ deployTarget.arch }} ·
        测试准确率 {{ deployTarget.metrics?.accuracy != null ? pct(deployTarget.metrics.accuracy, 2) : '未评估' }}
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="deployTarget = null">[ 取消 ]</button>
        <button class="btn btn--accent" type="button" :disabled="busyKey === deployTarget.key" @click="doDeploy">
          {{ busyKey === deployTarget.key ? '部署中…' : '[ 确认部署 ]' }}
        </button>
      </template>
    </ModalDialog>

    <!-- 删除确认 -->
    <ModalDialog v-if="deleteTarget" title="CONFIRM DELETE / 删除模型" @close="deleteTarget = null">
      <p class="page-sub" style="margin-top: 0">
        即将删除上传模型 <b>{{ deleteTarget.key }}</b>（{{ deleteTarget.name }}），模型文件会从磁盘移除，操作不可撤销。
      </p>
      <div class="field">
        <label class="label">输入模型 key 以确认：{{ deleteTarget.key }}</label>
        <input v-model.trim="deleteText" class="input" type="text" :placeholder="deleteTarget.key" />
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="deleteTarget = null">[ 取消 ]</button>
        <button
          class="btn btn--accent"
          type="button"
          :disabled="deleteText !== deleteTarget.key || busyKey === deleteTarget.key"
          @click="doDelete"
        >
          {{ busyKey === deleteTarget.key ? '删除中…' : '[ 确认删除 ]' }}
        </button>
      </template>
    </ModalDialog>

    <!-- 上传 -->
    <ModalDialog v-if="uploadOpen" title="UPLOAD MODEL / 上传模型" @close="uploadOpen = false">
      <div class="grid-2" style="gap: 12px; margin-bottom: 12px">
        <div class="field">
          <label class="label">MODEL KEY / 唯一标识 (2-48 位)</label>
          <input v-model.trim="uploadForm.key" class="input" type="text" placeholder="e.g. alexnet_v2" />
        </div>
        <div class="field">
          <label class="label">DISPLAY NAME / 显示名</label>
          <input v-model.trim="uploadForm.name" class="input" type="text" placeholder="e.g. AlexNet V2" />
        </div>
      </div>
      <div class="grid-2" style="gap: 12px; margin-bottom: 12px">
        <div class="field">
          <label class="label">ARCHITECTURE / 架构</label>
          <select v-model="uploadForm.arch" class="select">
            <option v-for="item in archChoices" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
        </div>
        <div class="field">
          <label class="label">IMG SIZE / 输入尺寸</label>
          <input v-model.number="uploadForm.img_size" class="input" type="number" min="64" max="512" />
        </div>
      </div>
      <div class="field" style="margin-bottom: 12px">
        <label class="label">NOTE / 备注</label>
        <input v-model.trim="uploadForm.note" class="input" type="text" placeholder="训练数据 / 实验批次说明" />
      </div>
      <div class="field">
        <label class="label">CHECKPOINT (.pth / .pt，≤ 256 MB，需含 model_state_dict 与 5 类 class_names)</label>
        <input ref="fileInput" class="input" type="file" accept=".pth,.pt" @change="onFileChange" />
      </div>
      <div v-if="uploadError" class="notice notice--error" style="margin-top: 10px">
        {{ uploadError }}
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="uploadOpen = false">[ 取消 ]</button>
        <button class="btn btn--accent" type="button" :disabled="uploading" @click="doUpload">
          {{ uploading ? '校验并上传中…' : '[ 上传并登记 ]' }}
        </button>
      </template>
    </ModalDialog>

    <!-- 详情 -->
    <ModalDialog v-if="detail" :title="`MODEL DETAIL / ${detail.spec.key}`" @close="detail = null">
      <div class="kpi-grid" style="grid-template-columns: repeat(4, 1fr); margin-top: 0">
        <div class="kpi">
          <div class="kpi__label">ARCH</div>
          <div class="kpi__value" style="font-size: 14px">{{ detail.spec.arch }}</div>
        </div>
        <div class="kpi">
          <div class="kpi__label">INPUT</div>
          <div class="kpi__value" style="font-size: 14px">{{ detail.spec.img_size }}px</div>
        </div>
        <div class="kpi">
          <div class="kpi__label">ACCURACY</div>
          <div class="kpi__value" style="font-size: 14px">
            {{ detail.spec.metrics?.accuracy != null ? pct(detail.spec.metrics.accuracy, 2) : '—' }}
          </div>
        </div>
        <div class="kpi">
          <div class="kpi__label">MACRO F1</div>
          <div class="kpi__value" style="font-size: 14px">
            {{ detail.spec.metrics?.macro_f1 != null ? pct(detail.spec.metrics.macro_f1, 2) : '—' }}
          </div>
        </div>
      </div>

      <p class="page-sub" style="margin: 12px 0">{{ detail.spec.note || '—' }}</p>
      <div class="notice" style="margin-bottom: 12px">
        文件：{{ detail.spec.file }} · {{ detail.spec.size_human }} ·
        {{ detail.spec.built_in ? '内置模型' : '管理员上传' }} ·
        {{ detail.spec.enabled ? '已启用' : '已停用' }}
        <template v-if="detail.checkpoint?.saved_at"> · 保存于 {{ detail.checkpoint.saved_at }}</template>
        <template v-if="detail.checkpoint?.best_epoch"> · 最佳 epoch {{ detail.checkpoint.best_epoch }}</template>
      </div>

      <template v-if="detail.metrics?.per_class?.length">
        <div class="control-title" style="margin-bottom: 6px">
          <span>PER-CLASS METRICS / 每类指标</span>
          <b>TEST {{ detail.metrics.test_size || '—' }} IMGS</b>
        </div>
        <div class="table-scroll" style="border: 1px solid var(--line)">
          <table class="data-table">
            <thead>
              <tr><th>类别</th><th class="num">Precision</th><th class="num">Recall</th><th class="num">F1</th><th class="num">样本</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in detail.metrics.per_class" :key="row.class">
                <td class="cell-class">{{ row.class }}</td>
                <td class="num">{{ row.precision.toFixed(3) }}</td>
                <td class="num">{{ row.recall.toFixed(3) }}</td>
                <td class="num">{{ row.f1.toFixed(3) }}</td>
                <td class="num">{{ row.support }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <template v-if="detail.metrics?.confusion_matrix?.length">
        <div class="control-title" style="margin: 14px 0 6px">
          <span>CONFUSION MATRIX / 混淆矩阵</span>
          <b>ROWS = TRUE</b>
        </div>
        <div class="table-scroll" style="border: 1px solid var(--line)">
          <table class="data-table">
            <thead>
              <tr>
                <th></th>
                <th v-for="name in detail.metrics.class_names || classNames" :key="name" class="num">{{ name }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in detail.metrics.confusion_matrix" :key="i">
                <td class="cell-class">{{ (detail.metrics.class_names || classNames)[i] }}</td>
                <td
                  v-for="(value, j) in row"
                  :key="j"
                  class="num"
                  :class="{ green: i === j }"
                >{{ value }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <div v-if="!detail.metrics" class="notice" style="margin-top: 12px">
        该模型暂无统一评估记录；可运行 `python 11.evaluate_three_models.py` 或 `python 9.evaluate.py` 生成。
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="detail = null">[ 关闭 ]</button>
        <button
          class="btn btn--accent"
          type="button"
          :disabled="detail.spec.deployed || !detail.spec.exists || !detail.spec.enabled"
          @click="askDeploy(detail.spec)"
        >
          [ 部署此模型 ]
        </button>
      </template>
    </ModalDialog>
  </main>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import ModalDialog from '../../components/ModalDialog.vue'
import { api } from '../../lib/api'
import { fmtBytes, pct } from '../../lib/format'
import { toastError, toastOk } from '../../lib/toast'

const summary = ref({})
const loading = ref(false)
const reloading = ref(false)
const query = ref('')
const busyKey = ref('')

const deployTarget = ref(null)
const deleteTarget = ref(null)
const deleteText = ref('')
const detail = ref(null)

const uploadOpen = ref(false)
const uploadForm = ref({ key: '', name: '', arch: 'hardware_cnn', img_size: 128, note: '' })
const uploadFile = ref(null)
const uploadError = ref('')
const uploading = ref(false)

const classNames = ['CPU', 'GPU', '内存条', '水冷', '风冷']

const models = computed(() => summary.value.models || [])
const archChoices = computed(() => summary.value.arch_choices || [])
const deployedAccuracy = computed(() => summary.value.deployed?.metrics?.accuracy ?? null)
const filteredModels = computed(() => {
  const q = query.value.toLowerCase()
  if (!q) return models.value
  return models.value.filter((row) =>
    [row.key, row.name, row.label, row.arch, row.family]
      .filter(Boolean)
      .some((text) => String(text).toLowerCase().includes(q)),
  )
})

function paramsText(row) {
  const params = row.metrics?.params
  if (!params) return '—'
  return `${(Number(params) / 1e6).toFixed(2)}M`
}

function pctText(value, digits = 2) {
  return value != null ? pct(value, digits) : '—'
}

async function load() {
  loading.value = true
  try {
    summary.value = await api('/models')
  } catch (err) {
    toastError(err.message || '模型列表加载失败')
  } finally {
    loading.value = false
  }
}

async function reloadRegistry() {
  reloading.value = true
  try {
    const data = await api('/admin/models/reload', { method: 'POST' })
    summary.value = { ...summary.value, models: data.models, deployed_key: data.deployed_key }
    await load()
    toastOk(data.message || '注册表已重载')
  } catch (err) {
    toastError(err.message || '重载失败')
  } finally {
    reloading.value = false
  }
}

function askDeploy(row) {
  deployTarget.value = row
}

async function doDeploy() {
  if (!deployTarget.value) return
  const key = deployTarget.value.key
  busyKey.value = key
  try {
    const data = await api(`/admin/models/${key}/deploy`, { method: 'POST' })
    toastOk(data.message || '部署已切换')
    deployTarget.value = null
    if (detail.value) detail.value = null
    await load()
  } catch (err) {
    toastError(err.message || '部署失败')
  } finally {
    busyKey.value = ''
  }
}

function askDelete(row) {
  deleteTarget.value = row
  deleteText.value = ''
}

async function doDelete() {
  if (!deleteTarget.value || deleteText.value !== deleteTarget.value.key) return
  const key = deleteTarget.value.key
  busyKey.value = key
  try {
    await api(`/admin/models/${key}`, { method: 'DELETE' })
    toastOk(`已删除模型 ${key}`)
    deleteTarget.value = null
    await load()
  } catch (err) {
    toastError(err.message || '删除失败')
  } finally {
    busyKey.value = ''
  }
}

async function toggleModel(row) {
  busyKey.value = row.key
  try {
    await api(`/admin/models/${row.key}`, {
      method: 'PATCH',
      body: { enabled: !row.enabled },
    })
    toastOk(`${row.key} 已${row.enabled ? '停用' : '启用'}`)
    await load()
  } catch (err) {
    toastError(err.message || '操作失败')
  } finally {
    busyKey.value = ''
  }
}

async function openDetail(row) {
  try {
    detail.value = await api(`/models/${row.key}`)
  } catch (err) {
    toastError(err.message || '详情加载失败')
  }
}

function openUpload() {
  uploadForm.value = { key: '', name: '', arch: 'hardware_cnn', img_size: 128, note: '' }
  uploadFile.value = null
  uploadError.value = ''
  uploadOpen.value = true
}

function onFileChange(event) {
  uploadFile.value = event.target.files?.[0] || null
}

async function doUpload() {
  uploadError.value = ''
  if (!uploadForm.value.key.trim()) {
    uploadError.value = '请填写模型 key'
    return
  }
  if (!uploadFile.value) {
    uploadError.value = '请选择 .pth / .pt 模型文件'
    return
  }
  const form = new FormData()
  form.append('file', uploadFile.value, uploadFile.value.name)
  form.append('key', uploadForm.value.key.trim())
  form.append('name', uploadForm.value.name.trim())
  form.append('arch', uploadForm.value.arch)
  form.append('img_size', String(uploadForm.value.img_size))
  form.append('note', uploadForm.value.note.trim())
  uploading.value = true
  try {
    const data = await api('/admin/models/upload', { method: 'POST', body: form })
    toastOk(data.message || '模型上传成功')
    uploadOpen.value = false
    await load()
  } catch (err) {
    uploadError.value = err.message || '上传失败'
  } finally {
    uploading.value = false
  }
}

onMounted(load)
</script>