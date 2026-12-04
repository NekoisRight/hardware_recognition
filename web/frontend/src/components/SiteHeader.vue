<template>
  <header class="site-header">
    <div class="status-strip">
      <div class="container status-strip__inner">
        <span class="status-cell"><i class="dot" :class="{ 'dot--live': isAdminVariant }"></i>SYS/ONLINE</span>
        <span class="status-cell">ENGINE v2.4</span>
        <span class="status-cell">API 127.0.0.1:8000</span>
        <span class="status-cell">
          {{ isAdminVariant ? 'MODE/ADMIN CONSOLE' : 'MODE/VISUAL INSPECTION' }}
        </span>
        <span class="status-cell">TZ {{ timezone }}</span>
        <span class="status-cell">{{ clock }}</span>
      </div>
    </div>

    <div class="container">
      <div class="masthead">
        <router-link :to="homePath" class="brand" aria-label="OPTIC-ARCHIVE 首页">
          <span class="brand__mark"><PrismMark /></span>
          <span class="brand__text">
            <span class="brand__title">OPTIC-ARCHIVE</span>
            <span class="brand__sub">
              视觉识别评测终端
              <span class="version-chip">[ENGINE v2.4]</span>
              <span v-if="isAdminVariant" class="version-chip" style="color: #c2410c">[ADMIN]</span>
            </span>
          </span>
        </router-link>

        <nav class="nav" aria-label="主导航">
          <router-link
            v-for="item in navItems"
            :key="item.to"
            :to="item.to"
            class="nav__link"
            :class="{ 'is-active': isActive(item) }"
          >
            {{ item.label }}
          </router-link>
        </nav>

        <div class="user-chip" v-if="authState.user">
          <span class="user-chip__role">{{ isAdmin ? 'ADMIN' : 'USER' }}</span>
          <strong>{{ authState.user.display_name || authState.user.username }}</strong>
          <span>@{{ authState.user.username }}</span>
        </div>

        <button class="nav__action" type="button" @click="toggleTheme">
          {{ theme === 'dark' ? '[ 档案模式 ]' : '[ 暗房模式 ]' }}
        </button>
        <button class="nav__action" type="button" @click="handleLogout">[ 退出 ]</button>
      </div>

      <nav class="mobile-nav" aria-label="移动端导航">
        <router-link
          v-for="item in navItems"
          :key="`m-${item.to}`"
          :to="item.to"
          class="nav__link"
          :class="{ 'is-active': isActive(item) }"
        >
          {{ item.label }}
        </router-link>
      </nav>
    </div>
  </header>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import PrismMark from './PrismMark.vue'
import { authState, clearSession, isAdmin } from '../lib/auth'
import { theme, toggleTheme } from '../lib/theme'
import { toastOk } from '../lib/toast'

const props = defineProps({
  variant: { type: String, default: 'user' },
})

const route = useRoute()
const router = useRouter()
const clock = ref('')
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'LOCAL'
let timer = null

const isAdminVariant = computed(() => props.variant === 'admin')
const homePath = computed(() => (isAdminVariant.value ? '/admin/overview' : '/detect'))

const userNav = [
  { to: '/detect', label: '[ 图像检测 ]' },
  { to: '/knowledge', label: '[ 硬件知识 ]' },
  { to: '/quiz', label: '[ 段位测试 ]' },
  { to: '/history', label: '[ 我的记录 ]' },
]

const adminNav = [
  { to: '/admin/overview', label: '[ 数据概览 ]' },
  { to: '/admin/users', label: '[ 用户管理 ]' },
  { to: '/admin/scores', label: '[ 成绩记录 ]' },
  { to: '/admin/models', label: '[ 模型管理 ]' },
  { to: '/detect', label: '[ 返回前端 ]' },
]

const navItems = computed(() => {
  if (isAdminVariant.value) {
    const items = [...adminNav]
    if (!isAdmin.value) items.pop()
    return items
  }
  const items = [...userNav]
  if (isAdmin.value) items.push({ to: '/admin/overview', label: '[ 后台 ]' })
  return items
})

function isActive(item) {
  if (item.to === '/detect' && route.path === '/') return true
  return route.path === item.to
}

function tick() {
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  clock.value = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
}

function handleLogout() {
  clearSession()
  toastOk('终端已断开连接')
  router.replace('/login')
}

onMounted(() => {
  tick()
  timer = window.setInterval(tick, 1000)
})

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>
