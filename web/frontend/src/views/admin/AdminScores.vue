<template>
  <main class="container">
    <div class="page-head">
      <div>
        <span class="eyebrow">ADMIN SECTION 03 · SCORE REGISTRY</span>
        <h1 class="page-title">成绩<em>记录管理</em></h1>
        <p class="page-sub">
          查看全部用户的每一次段位测试：分数、等级、评价、用时与逐题明细。管理员可删除单条成绩，
          也可以清空某个用户的全部成绩。
        </p>
      </div>
      <div class="row gap-8" style="flex-wrap: wrap">
        <button class="btn btn--accent" type="button" :disabled="!filters.user_id" @click="askClearUser">
          [ 清空当前用户成绩 ]
        </button>
        <button class="btn" type="button" :disabled="loading" @click="load(bounds.page)">
          {{ loading ? '刷新中…' : '[ 刷新 ]' }}
        </button>
      </div>
    </div>

    <div v-if="userLabel" class="notice" style="margin-top: 18px">
      当前过滤用户：<b>{{ userLabel }}</b>（USER_ID {{ filters.user_id }}） ·
      <router-link class="link-invert" to="/admin/scores">[ 清除用户过滤 ]</router-link>
    </div>

    <div class="toolbar" style="border-top: 1px solid var(--line); margin-top: 18px">
      <div class="field" style="min-width: 190px">
        <span class="label">SEARCH USER / 用户搜索</span>
        <input
          v-model.trim="filters.q"
          class="input"
          type="search"
          placeholder="用户名 / 显示名"
          @keyup.enter="applyFilters"
        />
      </div>
      <div class="field">
        <span class="label">LEVEL</span>
        <select v-model="filters.level" class="select" @change="applyFilters">
          <option value="">全部等级</option>
          <option v-for="row in ladder" :key="row.code" :value="row.code">
            {{ row.code }} · {{ row.title }}
          </option>
        </select>
      </div>
      <div class="field">
        <span class="label">USER ID</span>
        <input
          v-model.trim="filters.user_id"
          class="input"
          type="number"
          min="1"
          placeholder="可选"
          @keyup.enter="applyFilters"
        />
      </div>
      <button class="btn btn--sm" type="button" @click="applyFilters">[ 应用筛选 ]</button>
      <button class="btn btn--sm btn--ghost" type="button" @click="resetFilters">[ 重置 ]</button>
      <span class="spacer"></span>
      <span class="label">TOTAL {{ bounds.total || 0 }} ATTEMPTS</span>
    </div>

    <div class="table-panel" style="border-top: 0; margin-top: 0">
      <div class="table-panel__head">
        <span>QUIZ ATTEMPTS · ALL USERS</span>
        <span class="spacer"></span>
        <span class="label">
          {{ Object.entries(levelSummary).map(([k, v]) => `${k}:${v}`).join(' · ') || 'NO DATA' }}
        </span>
      </div>

      <div class="table-scroll" style="border: 0">
        <table class="data-table">
          <thead>
            <tr>
              <th>#</th>
              <th>USER</th>
              <th class="num">SCORE</th>
              <th>LEVEL</th>
              <th>VERDICT</th>
              <th class="num">DURATION</th>
              <th>SUBMITTED</th>
              <th>ACTIONS</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in items" :key="row.id">
              <td class="cell-id">{{ row.id }}</td>
              <td>
                {{ row.display_name }} <span class="muted">@{{ row.username }}</span>
                <span class="muted" style="font-size: 8px">#{{ row.user_id }}</span>
              </td>
              <td class="num">{{ row.score }} / {{ row.total }}</td>
              <td>
                <span class="mono" :class="toneClass(row.level_code)">{{ row.level_code }}</span>
                <span class="muted" style="font-size: 9px"> · {{ row.level_title }}</span>
              </td>
              <td class="muted" style="max-width: 300px; font-family: var(--sans); font-size: 11px">
                {{ truncate(row.verdict, 44) }}
              </td>
              <td class="num">{{ fmtDuration(row.duration_ms) }}</td>
              <td>{{ fmtDateTime(row.created_at) }}</td>
              <td style="white-space: nowrap">
                <button class="btn btn--sm" type="button" @click="openDetail(row.id)">[ 明细 ]</button>
                <button class="btn btn--sm" type="button" style="margin-left: 4px" @click="askDelete(row)">
                  [ 删除 ]
                </button>
              </td>
            </tr>
            <tr v-if="!items.length">
              <td colspan="8"><div class="table-empty">没有匹配的成绩记录</div></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="table-panel__foot">
        <span>每页 {{ bounds.page_size }} 条 · 按提交时间倒序</span>
        <span class="pager">
          <button class="btn btn--sm" type="button" :disabled="bounds.page <= 1" @click="changePage(-1)">
            [ 上一页 ]
          </button>
          <span class="mono">{{ bounds.page }} / {{ bounds.pages }}</span>
          <button
            class="btn btn--sm"
            type="button"
            :disabled="bounds.page >= bounds.pages"
            @click="changePage(1)"
          >
            [ 下一页 ]
          </button>
        </span>
      </div>
    </div>

    <!-- 明细 -->
    <ModalDialog v-if="detail" title="ATTEMPT DETAIL / 成绩明细" @close="detail = null">
      <div v-if="detailLoading" class="empty"><strong>读取中</strong>LOADING…</div>
      <template v-else>
        <div class="row" style="justify-content: space-between; gap: 12px; flex-wrap: wrap">
          <div>
            <div class="label">ATTEMPT #{{ detail.id }} · USER #{{ detail.user_id }}</div>
            <div class="serif" style="font-size: 30px; font-weight: 700; line-height: 1.1">
              {{ detail.score }} / {{ detail.total }}
            </div>
            <div class="mono" style="font-size: 9px; margin-top: 4px">
              {{ detail.display_name }} @{{ detail.username }} · {{ fmtDateTime(detail.created_at) }} ·
              {{ fmtDuration(detail.duration_ms) }}
            </div>
          </div>
          <span class="stamp stamp--pass">{{ detail.level_code }} · {{ detail.level_title }}</span>
        </div>
        <p class="notice" style="margin: 12px 0">{{ detail.verdict }}</p>
        <div class="table-scroll" style="border: 1px solid var(--line)">
          <table class="data-table">
            <thead>
              <tr><th>#</th><th>YOUR</th><th>ANSWER</th><th>IMAGE</th><th>STATUS</th></tr>
            </thead>
            <tbody>
              <tr v-for="row in detail.detail?.questions || []" :key="row.id">
                <td class="cell-id">Q{{ String(row.index).padStart(2, '0') }}</td>
                <td>{{ row.your_choice_label }}</td>
                <td class="cell-class">{{ row.correct_label }}</td>
                <td class="cell-bbox">{{ row.source_file }}</td>
                <td>
                  <span class="mono" :class="row.correct ? 'green' : 'danger'">
                    {{ row.correct ? 'PASS' : 'FAIL' }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="modal__foot" style="margin: 12px -14px -14px; padding: 10px 14px">
          <button class="btn btn--sm" type="button" @click="deleteFromDetail(detail)">
            [ 删除这条成绩 ]
          </button>
        </div>
      </template>
    </ModalDialog>

    <!-- 删除确认 -->
    <ModalDialog v-if="deleteTarget" title="CONFIRM DELETE / 删除成绩" @close="deleteTarget = null">
      <div class="notice notice--error">
        确认删除成绩 #{{ deleteTarget.id }}（{{ deleteTarget.display_name }} @{{ deleteTarget.username }}，
        {{ deleteTarget.score }}/{{ deleteTarget.total }}，{{ fmtDateTime(deleteTarget.created_at) }}）？
        删除后不可恢复。
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="deleteTarget = null">[ 取消 ]</button>
        <button class="btn btn--accent" type="button" :disabled="deleting" @click="removeAttempt">
          {{ deleting ? '删除中…' : '[ 确认删除 ]' }}
        </button>
      </template>
    </ModalDialog>

    <!-- 清空用户成绩 -->
    <ModalDialog v-if="clearTarget" title="CLEAR USER ATTEMPTS / 清空用户成绩" @close="clearTarget = null">
      <div class="notice notice--error">
        即将清空 <b>{{ userLabel }}</b> 的全部 {{ bounds.total }} 条测试成绩。该操作不可撤销，但不会删除用户账号。
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="clearTarget = null">[ 取消 ]</button>
        <button class="btn btn--accent" type="button" :disabled="clearing" @click="clearUserAttempts">
          {{ clearing ? '清空中…' : '[ 确认清空 ]' }}
        </button>
      </template>
    </ModalDialog>
  </main>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ModalDialog from '../../components/ModalDialog.vue'
import { api } from '../../lib/api'
import { fmtDateTime, fmtDuration, truncate } from '../../lib/format'
import { toastError, toastOk } from '../../lib/toast'

const route = useRoute()
const router = useRouter()

const items = ref([])
const bounds = reactive({ page: 1, page_size: 20, total: 0, pages: 1 })
const levelSummary = ref({})
const ladder = ref([])
const loading = ref(false)
const userLabel = ref('')

const filters = reactive({
  q: '',
  level: '',
  user_id: route.query.user_id ? String(route.query.user_id) : '',
})

const detail = ref(null)
const detailLoading = ref(false)
const deleteTarget = ref(null)
const deleting = ref(false)
const clearTarget = ref(false)
const clearing = ref(false)

async function load(page = 1) {
  loading.value = true
  try {
    const data = await api('/admin/attempts', {
      params: {
        q: filters.q,
        level: filters.level,
        user_id: filters.user_id || undefined,
        page,
        page_size: bounds.page_size,
      },
    })
    items.value = data.items || []
    Object.assign(bounds, data.bounds)
    levelSummary.value = data.level_summary || {}
    if (items.value.length && filters.user_id) {
      const first = items.value[0]
      userLabel.value = `${first.display_name} @${first.username}`
    } else if (!filters.user_id) {
      userLabel.value = ''
    }
  } catch (err) {
    toastError(err.message || '成绩列表加载失败')
  } finally {
    loading.value = false
  }
}

async function loadMeta() {
  try {
    const data = await api('/quiz/meta')
    ladder.value = data.levels || []
  } catch {
    /* 元信息失败不影响列表 */
  }
}

function applyFilters() {
  if (filters.user_id) {
    router.replace({ query: { ...route.query, user_id: filters.user_id } })
  } else if (route.query.user_id) {
    const query = { ...route.query }
    delete query.user_id
    router.replace({ query })
  }
  load(1)
}

function resetFilters() {
  filters.q = ''
  filters.level = ''
  filters.user_id = ''
  if (route.query.user_id) {
    const query = { ...route.query }
    delete query.user_id
    router.replace({ query })
  }
  userLabel.value = ''
  load(1)
}

function changePage(delta) {
  const next = Math.min(bounds.pages, Math.max(1, bounds.page + delta))
  if (next !== bounds.page) load(next)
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

function askDelete(row) {
  deleteTarget.value = row
}

async function removeAttempt() {
  if (!deleteTarget.value) return
  deleting.value = true
  try {
    await api(`/admin/attempts/${deleteTarget.value.id}`, { method: 'DELETE' })
    toastOk(`成绩 #${deleteTarget.value.id} 已删除`)
    deleteTarget.value = null
    await load(bounds.page)
  } catch (err) {
    toastError(err.message || '删除失败')
  } finally {
    deleting.value = false
  }
}

async function deleteFromDetail(row) {
  detail.value = null
  askDelete(row)
}

function askClearUser() {
  if (!filters.user_id) return
  clearTarget.value = true
}

async function clearUserAttempts() {
  if (!filters.user_id) return
  clearing.value = true
  try {
    const data = await api(`/admin/users/${filters.user_id}/attempts`, { method: 'DELETE' })
    toastOk(`已清空该用户 ${data.removed} 条成绩`)
    clearTarget.value = false
    await load(1)
  } catch (err) {
    toastError(err.message || '清空失败')
  } finally {
    clearing.value = false
  }
}

function toneClass(code) {
  return { S: 'accent', A: 'green', B: '', C: 'muted', D: 'danger' }[code] || ''
}

watch(
  () => route.query.user_id,
  (value) => {
    const next = value ? String(value) : ''
    if (filters.user_id !== next) {
      filters.user_id = next
      load(1)
    }
  },
)

onMounted(async () => {
  await loadMeta()
  await load(1)
})
</script>
