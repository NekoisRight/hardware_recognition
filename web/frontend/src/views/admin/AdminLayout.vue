<template>
  <div class="page">
    <SiteHeader variant="admin" />

    <section class="admin-banner">
      <div class="admin-banner__stripe"></div>
      <div class="container admin-banner__inner">
        <div>
          <span class="admin-badge"><i></i> RESTRICTED ACCESS · 后台界面</span>
          <h1 class="admin-title">后台<em>管理控制台</em></h1>
          <p class="page-sub">
            ADMIN CONSOLE // 当前处于管理员后台界面：可管理全部用户、查看并操作所有测试成绩、监控识别调用统计。
          </p>
        </div>
        <div class="stack" style="align-items: flex-end; gap: 4px; text-align: right">
          <span class="label">SIGNED IN AS / 当前管理员</span>
          <strong class="serif" style="font-size: 22px; font-weight: 600">
            {{ authState.user?.display_name || authState.user?.username || '—' }}
          </strong>
          <span class="mono accent" style="font-size: 9px">
            @{{ authState.user?.username }} · ROLE/ADMIN
          </span>
          <span class="admin-note">
            所有写操作即时生效; 删除不可撤销。危险操作前请再次确认目标账号。
          </span>
        </div>
      </div>
    </section>

    <router-view />
    <SiteFooter />
  </div>
</template>

<script setup>
import { watch } from 'vue'
import { useRoute } from 'vue-router'
import SiteFooter from '../../components/SiteFooter.vue'
import SiteHeader from '../../components/SiteHeader.vue'
import { authState } from '../../lib/auth'

const route = useRoute()

watch(
  () => route.meta.title,
  (title) => {
    document.title = `${title || '后台管理'} · OPTIC-ARCHIVE // ADMIN CONSOLE`
  },
  { immediate: true },
)
</script>
