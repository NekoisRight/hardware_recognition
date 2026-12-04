import { createRouter, createWebHashHistory } from 'vue-router'
import { authState } from './lib/auth'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('./views/LoginView.vue'),
    meta: { public: true, title: '终端登录' },
  },
  {
    path: '/',
    component: () => import('./views/UserLayout.vue'),
    meta: { requiresAuth: true },
    children: [
      { path: '', redirect: '/detect' },
      {
        path: 'detect',
        name: 'detect',
        component: () => import('./views/user/DetectionView.vue'),
        meta: { title: '图像检测' },
      },
      {
        path: 'knowledge',
        name: 'knowledge',
        component: () => import('./views/user/KnowledgeView.vue'),
        meta: { title: '硬件知识库' },
      },
      {
        path: 'quiz',
        name: 'quiz',
        component: () => import('./views/user/QuizView.vue'),
        meta: { title: '硬件辨识段位测试' },
      },
      {
        path: 'history',
        name: 'history',
        component: () => import('./views/user/HistoryView.vue'),
        meta: { title: '我的测试记录' },
      },
    ],
  },
  {
    path: '/admin',
    component: () => import('./views/admin/AdminLayout.vue'),
    meta: { requiresAuth: true, requiresAdmin: true },
    children: [
      { path: '', redirect: '/admin/overview' },
      {
        path: 'overview',
        name: 'admin-overview',
        component: () => import('./views/admin/AdminOverview.vue'),
        meta: { title: '数据概览' },
      },
      {
        path: 'users',
        name: 'admin-users',
        component: () => import('./views/admin/AdminUsers.vue'),
        meta: { title: '用户管理' },
      },
      {
        path: 'scores',
        name: 'admin-scores',
        component: () => import('./views/admin/AdminScores.vue'),
        meta: { title: '成绩记录' },
      },
      {
        path: 'models',
        name: 'admin-models',
        component: () => import('./views/admin/ModelAdminView.vue'),
        meta: { title: '模型管理' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/detect' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

router.beforeEach((to) => {
  const authed = Boolean(authState.token)
  const admin = authState.user?.role === 'admin'

  if (to.meta.requiresAuth && !authed) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.meta.requiresAdmin && !admin) {
    return { path: '/detect' }
  }
  if (to.path === '/login' && authed) {
    return admin ? '/admin/overview' : '/detect'
  }
  return true
})

export default router
