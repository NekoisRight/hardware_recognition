<template>
  <main class="container">
    <div class="page-head">
      <div>
        <span class="eyebrow">ADMIN SECTION 02 · ACCOUNT REGISTRY</span>
        <h1 class="page-title">用户<em>管理</em></h1>
        <p class="page-sub">
          对全部已知账号做增删改查：新建账号、调整角色与状态、重置密码、删除账号及其成绩。
          删除用户会级联删除该用户的全部测试记录，操作不可撤销。
        </p>
      </div>
      <div class="row gap-8" style="flex-wrap: wrap">
        <button class="btn btn--accent" type="button" @click="openCreate">[ 新建用户 ]</button>
        <button class="btn" type="button" :disabled="loading" @click="load">
          {{ loading ? '刷新中…' : '[ 刷新 ]' }}
        </button>
      </div>
    </div>

    <div class="toolbar" style="border-top: 1px solid var(--line); margin-top: 18px">
      <div class="field">
        <span class="label">SEARCH / 搜索</span>
        <input
          v-model.trim="filters.q"
          class="input"
          type="search"
          placeholder="用户名 / 显示名"
          @keyup.enter="applyFilters"
        />
      </div>
      <div class="field">
        <span class="label">ROLE</span>
        <select v-model="filters.role" class="select" @change="applyFilters">
          <option value="">全部角色</option>
          <option value="user">user · 普通用户</option>
          <option value="admin">admin · 管理员</option>
        </select>
      </div>
      <div class="field">
        <span class="label">STATUS</span>
        <select v-model="filters.status" class="select" @change="applyFilters">
          <option value="">全部状态</option>
          <option value="active">active · 启用</option>
          <option value="disabled">disabled · 停用</option>
        </select>
      </div>
      <button class="btn btn--sm" type="button" @click="applyFilters">[ 应用筛选 ]</button>
      <button class="btn btn--sm btn--ghost" type="button" @click="resetFilters">[ 重置 ]</button>
      <span class="spacer"></span>
      <span class="label">TOTAL {{ bounds.total || 0 }} USERS</span>
    </div>

    <div class="table-panel" style="border-top: 0; margin-top: 0">
      <div class="table-panel__head">
        <span>USER REGISTRY</span>
        <span class="spacer"></span>
        <span>{{ bounds.page }} / {{ bounds.pages }} PAGE</span>
      </div>

      <div class="table-scroll" style="border: 0">
        <table class="data-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>USERNAME</th>
              <th>DISPLAY NAME</th>
              <th>ROLE</th>
              <th>STATUS</th>
              <th class="num">ATTEMPTS</th>
              <th class="num">BEST</th>
              <th class="num">AVG</th>
              <th>CREATED</th>
              <th>LAST LOGIN</th>
              <th>ACTIONS</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in items" :key="row.id">
              <td class="cell-id">{{ row.id }}</td>
              <td>
                @{{ row.username }}
                <span v-if="row.id === authState.user?.id" class="tag tag--accent" style="margin-left: 4px">YOU</span>
              </td>
              <td class="cell-class">{{ row.display_name }}</td>
              <td>
                <span class="role-chip" :class="row.role === 'admin' ? 'role-chip--admin' : 'role-chip--user'">
                  {{ row.role }}
                </span>
              </td>
              <td>
                <span class="status-chip" :class="{ 'status-chip--off': row.status !== 'active' }">
                  {{ row.status }}
                </span>
              </td>
              <td class="num">{{ row.attempts ?? 0 }}</td>
              <td class="num">{{ row.best_score ?? '—' }}</td>
              <td class="num">{{ row.avg_score != null ? Number(row.avg_score).toFixed(2) : '—' }}</td>
              <td>{{ fmtDateTime(row.created_at) }}</td>
              <td>{{ row.last_login_at ? fmtDateTime(row.last_login_at) : '—' }}</td>
              <td style="white-space: nowrap">
                <button class="btn btn--sm" type="button" @click="openEdit(row)">[ 编辑 ]</button>
                <button class="btn btn--sm" type="button" style="margin-left: 4px" @click="goScores(row)">[ 成绩 ]</button>
                <button
                  class="btn btn--sm"
                  type="button"
                  style="margin-left: 4px"
                  :disabled="row.id === authState.user?.id"
                  @click="askDelete(row)"
                >
                  [ 删除 ]
                </button>
              </td>
            </tr>
            <tr v-if="!items.length">
              <td colspan="11"><div class="table-empty">没有匹配的用户</div></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="table-panel__foot">
        <span>每页 {{ bounds.page_size }} 条</span>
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

    <!-- 新建 / 编辑 -->
    <ModalDialog
      v-if="formOpen"
      :title="formMode === 'create' ? 'CREATE USER / 新建用户' : 'EDIT USER / 编辑用户'"
      @close="formOpen = false"
    >
      <div class="field" style="margin-bottom: 12px">
        <label class="label">USERNAME / 用户名 (3-24 位字母数字 _ . -)</label>
        <input
          v-model.trim="form.username"
          class="input"
          type="text"
          :disabled="formMode === 'edit'"
          placeholder="e.g. operator_07"
        />
      </div>
      <div class="field" style="margin-bottom: 12px">
        <label class="label">
          {{ formMode === 'create' ? 'PASSWORD / 初始密码（至少 6 位）' : 'RESET PASSWORD / 重置密码（留空表示不修改）' }}
        </label>
        <input
          v-model="form.password"
          class="input"
          type="text"
          :placeholder="formMode === 'create' ? '至少 6 位' : '留空则保持原密码'"
          autocomplete="new-password"
        />
      </div>
      <div class="field" style="margin-bottom: 12px">
        <label class="label">DISPLAY NAME / 显示名</label>
        <input v-model.trim="form.display_name" class="input" type="text" placeholder="显示名称" />
      </div>
      <div class="grid-2" style="gap: 12px">
        <div class="field">
          <label class="label">ROLE / 角色</label>
          <select v-model="form.role" class="select" :disabled="form.user?.id === authState.user?.id">
            <option value="user">user · 普通用户</option>
            <option value="admin">admin · 管理员</option>
          </select>
        </div>
        <div class="field">
          <label class="label">STATUS / 状态</label>
          <select
            v-model="form.status"
            class="select"
            :disabled="formMode === 'create' || form.user?.id === authState.user?.id"
          >
            <option value="active">active · 启用</option>
            <option value="disabled">disabled · 停用</option>
          </select>
        </div>
      </div>
      <div v-if="formError" class="notice notice--error" style="margin-top: 12px">{{ formError }}</div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="formOpen = false">[ 取消 ]</button>
        <button class="btn btn--accent" type="button" :disabled="saving" @click="submitForm">
          <span v-if="saving" class="spinner"></span>
          {{ saving ? '保存中…' : formMode === 'create' ? '[ 创建账号 ]' : '[ 保存修改 ]' }}
        </button>
      </template>
    </ModalDialog>

    <!-- 删除确认 -->
    <ModalDialog v-if="confirmTarget" title="CONFIRM DELETE / 删除用户" @close="confirmTarget = null">
      <div class="notice notice--error" style="margin-bottom: 10px">
        即将删除账号 <b>@{{ confirmTarget.username }}</b>（{{ confirmTarget.display_name }}）。
        该用户的 {{ confirmTarget.attempts ?? 0 }} 条测试成绩会被级联删除，且无法恢复。
      </div>
      <div class="field">
        <label class="label">请输入用户名以确认</label>
        <input v-model.trim="confirmText" class="input" type="text" :placeholder="confirmTarget.username" />
      </div>
      <template #footer>
        <button class="btn btn--ghost" type="button" @click="confirmTarget = null">[ 取消 ]</button>
        <button
          class="btn btn--accent"
          type="button"
          :disabled="confirmText !== confirmTarget.username || deleting"
          @click="removeUser"
        >
          {{ deleting ? '删除中…' : '[ 确认删除 ]' }}
        </button>
      </template>
    </ModalDialog>
  </main>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import ModalDialog from '../../components/ModalDialog.vue'
import { api } from '../../lib/api'
import { authState } from '../../lib/auth'
import { fmtDateTime } from '../../lib/format'
import { toastError, toastOk } from '../../lib/toast'

const router = useRouter()

const items = ref([])
const bounds = reactive({ page: 1, page_size: 20, total: 0, pages: 1 })
const loading = ref(false)

const filters = reactive({ q: '', role: '', status: '' })

const formOpen = ref(false)
const formMode = ref('create')
const form = reactive({
  user: null,
  username: '',
  password: '',
  display_name: '',
  role: 'user',
  status: 'active',
})
const saving = ref(false)
const formError = ref('')

const confirmTarget = ref(null)
const confirmText = ref('')
const deleting = ref(false)

async function load(page = bounds.page) {
  loading.value = true
  try {
    const data = await api('/admin/users', {
      params: {
        q: filters.q,
        role: filters.role,
        status: filters.status,
        page,
        page_size: bounds.page_size,
      },
    })
    items.value = data.items || []
    Object.assign(bounds, data.bounds)
  } catch (err) {
    toastError(err.message || '用户列表加载失败')
  } finally {
    loading.value = false
  }
}

function applyFilters() {
  load(1)
}

function resetFilters() {
  filters.q = ''
  filters.role = ''
  filters.status = ''
  load(1)
}

function changePage(delta) {
  const next = Math.min(bounds.pages, Math.max(1, bounds.page + delta))
  if (next !== bounds.page) load(next)
}

function openCreate() {
  formMode.value = 'create'
  Object.assign(form, {
    user: null,
    username: '',
    password: '',
    display_name: '',
    role: 'user',
    status: 'active',
  })
  formError.value = ''
  formOpen.value = true
}

function openEdit(row) {
  formMode.value = 'edit'
  Object.assign(form, {
    user: row,
    username: row.username,
    password: '',
    display_name: row.display_name,
    role: row.role,
    status: row.status,
  })
  formError.value = ''
  formOpen.value = true
}

async function submitForm() {
  formError.value = ''
  if (formMode.value === 'create') {
    if (!/^[A-Za-z0-9_.-]{3,24}$/.test(form.username)) {
      formError.value = '用户名需为 3-24 位字母、数字、下划线、点或短横线'
      return
    }
    if (form.password.length < 6) {
      formError.value = '密码至少 6 位'
      return
    }
  } else if (form.password && form.password.length < 6) {
    formError.value = '新密码至少 6 位'
    return
  }
  saving.value = true
  try {
    if (formMode.value === 'create') {
      await api('/admin/users', {
        method: 'POST',
        body: {
          username: form.username,
          password: form.password,
          display_name: form.display_name,
          role: form.role,
        },
      })
      toastOk(`用户 @${form.username} 已创建`)
    } else {
      const payload = {
        display_name: form.display_name,
        role: form.role,
        status: form.status,
      }
      if (form.password) payload.password = form.password
      await api(`/admin/users/${form.user.id}`, { method: 'PUT', body: payload })
      toastOk(`用户 @${form.username} 已更新`)
    }
    formOpen.value = false
    await load()
  } catch (err) {
    formError.value = err.message || '保存失败'
    toastError(formError.value)
  } finally {
    saving.value = false
  }
}

function askDelete(row) {
  confirmTarget.value = row
  confirmText.value = ''
}

async function removeUser() {
  if (!confirmTarget.value || confirmText.value !== confirmTarget.value.username) return
  deleting.value = true
  try {
    const data = await api(`/admin/users/${confirmTarget.value.id}`, { method: 'DELETE' })
    toastOk(`已删除 @${data.deleted_user} 及其 ${data.deleted_attempts} 条成绩`)
    confirmTarget.value = null
    await load()
  } catch (err) {
    toastError(err.message || '删除失败')
  } finally {
    deleting.value = false
  }
}

function goScores(row) {
  router.push({ path: '/admin/scores', query: { user_id: row.id } })
}

onMounted(() => load(1))
</script>
