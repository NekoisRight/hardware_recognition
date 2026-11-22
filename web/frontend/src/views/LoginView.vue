<template>
  <div class="login-page">
    <section class="login-poster">
      <div class="login-poster__top">
        <span>OPTIC-ARCHIVE // PLATE NO. 001</span>
        <span>{{ today }}</span>
      </div>

      <div class="row gap-16" style="align-items: flex-start">
        <span class="brand__mark" style="width: 54px; height: 54px; flex: 0 0 auto">
          <PrismMark />
        </span>
        <div>
          <div class="label">VISUAL RECOGNITION BENCH · CLASSICAL ARCHIVE EDITION</div>
          <h1 class="login-title">
            <span>OPTIC</span>
            <span><em>ARCHIVE</em></span>
          </h1>
        </div>
      </div>

      <p class="login-lede">
        高精度图像特征解析与目标检测实验台。把一张硬件照片交给部署模型，读取类别、置信度与启发式识别框；
        也可以打开摄像头做实时判别，或进入段位测试检验你的硬件眼力。
      </p>

      <figure class="login-figure">
        <img :src="posterImage" alt="CPU 样本图与识别框" />
        <div class="login-figure__box">
          <span>OBJECT_01 [98.4%]</span>
        </div>
        <figcaption class="login-figure__label">
          FIG. A — CPU / CENTRAL PROCESSING UNIT · TEST SPLIT 144
        </figcaption>
      </figure>

      <div class="login-poster__foot">
        <div>
          ENGINE v2.4 · KD-MOBILEVNET3-SMALL<br />
          TEST ACC 87.50% · 1.52M PARAMS · CPU 4.3 MS
        </div>
        <div style="text-align: right">
          FASTAPI / VUE 3<br />
          LOCAL BENCH · NOT FOR PRODUCTION
        </div>
      </div>
    </section>

    <section class="login-panel">
      <div class="login-card">
        <div class="login-card__head">
          <span>TERMINAL ACCESS</span>
          <button class="icon-btn" type="button" style="width: 24px; height: 24px; font-size: 11px"
            @click="toggleTheme">
            {{ theme === 'dark' ? '☀' : '☾' }}
          </button>
        </div>

        <div class="login-card__body">
          <h2 class="login-card__title">终端登录</h2>
          <p class="login-card__sub">AUTH REQUIRED · ROLE ROUTING ENABLED</p>

          <form @submit.prevent="handleSubmit">
            <div class="field">
              <label class="label" for="login-username">USERNAME / 用户名</label>
              <input
                id="login-username"
                v-model.trim="username"
                class="input input--lg"
                type="text"
                autocomplete="username"
                placeholder="admin"
                :disabled="loading"
              />
            </div>

            <div class="field">
              <label class="label" for="login-password">PASSWORD / 密码</label>
              <div style="position: relative">
                <input
                  id="login-password"
                  v-model="password"
                  class="input input--lg"
                  :type="showPassword ? 'text' : 'password'"
                  autocomplete="current-password"
                  placeholder="••••••••"
                  :disabled="loading"
                  style="padding-right: 64px"
                />
                <button
                  type="button"
                  class="mono"
                  style="position: absolute; right: 8px; top: 50%; transform: translateY(-50%);
                    border: 1px solid var(--line); background: transparent; font-size: 9px;
                    letter-spacing: .08em; padding: 3px 5px"
                  @click="showPassword = !showPassword"
                >
                  {{ showPassword ? 'HIDE' : 'SHOW' }}
                </button>
              </div>
            </div>

            <div v-if="error" class="notice notice--error" style="margin-top: 4px">
              {{ error }}
            </div>

            <div class="login-card__actions">
              <button class="btn btn--accent btn--block" type="submit" :disabled="loading">
                <span v-if="loading" class="spinner"></span>
                {{ loading ? '校验中…' : '[ 进入终端 ]' }}
              </button>
            </div>
          </form>

          <div class="demo-accounts">
            <div class="demo-accounts__title">DEMO ACCOUNTS · 点击填入</div>
            <button
              v-for="account in demoAccounts"
              :key="account.username"
              class="demo-row"
              type="button"
              @click="fill(account)"
            >
              <b>{{ account.username }}</b>
              <span>{{ account.role === 'admin' ? '管理员 / ADMIN' : '普通用户 / USER' }}</span>
            </button>
            <div class="label" style="margin-top: 6px; font-size: 8px">
              角色决定进入用户端或后台，账号由管理员在后台维护。
            </div>
          </div>
        </div>

        <div class="login-card__foot">
          <span>SECURE SESSION · HMAC-SHA256</span>
          <span>{{ API_ORIGIN.replace(/^https?:\/\//, '') }}</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import PrismMark from '../components/PrismMark.vue'
import { API_ORIGIN, mediaUrl } from '../lib/api'
import { login, refreshMe } from '../lib/auth'
import { theme, toggleTheme } from '../lib/theme'
import { toastError, toastOk } from '../lib/toast'

const router = useRouter()
const username = ref('')
const password = ref('')
const showPassword = ref(false)
const loading = ref(false)
const error = ref('')

const demoAccounts = [
  { username: 'admin', password: 'admin123', role: 'admin' },
  { username: 'user', password: 'user123', role: 'user' },
  { username: 'guest', password: 'guest123', role: 'user' },
]

const posterImage = mediaUrl('/media/class/CPU.jpg')
const today = computed(() =>
  new Intl.DateTimeFormat('zh-CN', { dateStyle: 'long' }).format(new Date()),
)

function fill(account) {
  username.value = account.username
  password.value = account.password
  error.value = ''
}

async function handleSubmit() {
  error.value = ''
  if (!username.value || !password.value) {
    error.value = '请输入用户名与密码'
    return
  }
  loading.value = true
  try {
    const data = await login(username.value, password.value)
    try {
      await refreshMe()
    } catch {
      /* 登录成功即可，me 失败不阻塞跳转 */
    }
    toastOk(`欢迎回来，${data.user.display_name || data.user.username} · ${data.user.role.toUpperCase()}`)
    router.replace(data.redirect || (data.user.role === 'admin' ? '/admin/overview' : '/detect'))
  } catch (err) {
    error.value = err.message || '登录失败'
    toastError(error.value)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  document.title = 'OPTIC-ARCHIVE // 终端登录'
})
</script>
