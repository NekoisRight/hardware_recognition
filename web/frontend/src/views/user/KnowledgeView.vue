<template>
  <main class="container">
    <div class="page-head">
      <div>
        <span class="eyebrow">SECTION 02 · HARDWARE ARCHIVE</span>
        <h1 class="page-title">硬件<em>知识档案</em></h1>
        <p class="page-sub">
          五类硬件、{{ overview?.total_entries || 0 }} 条预置 wiki 条目。识别完成后，置信率下方会直接引用当前硬件的摘要；
          这里可以按类别或关键词查阅完整参数、结构说明与视检要点。
        </p>
      </div>
      <div class="stack" style="align-items: flex-end; gap: 4px">
        <span class="label">ARCHIVE STATUS</span>
        <span class="mono" style="font-size: 18px">{{ overview?.total_entries || 0 }} ENTRIES / 5 CLASSES</span>
        <div class="row gap-8">
          <input
            v-model.trim="query"
            class="input"
            type="search"
            placeholder="搜索：热管 / 位宽 / LGA…"
            style="width: 220px"
            @keyup.enter="runSearch"
          />
          <button class="btn btn--sm" type="button" :disabled="searching" @click="runSearch">
            [ 检索 ]
          </button>
        </div>
      </div>
    </div>

    <div class="tab-strip" role="tablist">
      <button
        v-for="(row, index) in overview?.classes || []"
        :key="row.name"
        class="tab-strip__btn"
        :class="{ 'is-active': row.name === activeName }"
        type="button"
        role="tab"
        @click="openClass(row.name)"
      >
        {{ String(index + 1).padStart(2, '0') }} · {{ row.name }}
        <span style="opacity: 0.7">/ {{ row.label }}</span>
      </button>
    </div>

    <div v-if="searchHits.length" class="table-panel" style="margin-top: 18px">
      <div class="table-panel__head">
        <span>SEARCH RESULTS · {{ searchHits.length }} HITS</span>
        <span class="spacer"></span>
        <button class="btn btn--sm" type="button" @click="clearSearch">[ 清除 ]</button>
      </div>
      <div style="padding: 10px 12px">
        <button
          v-for="hit in searchHits"
          :key="hit.id"
          class="search-hit"
          type="button"
          @click="jumpTo(hit)"
        >
          <span class="mono accent" style="font-size: 9px">{{ hit.class }} · {{ hit.id }}</span>
          <strong style="font-family: var(--serif); font-size: 15px">{{ hit.title }}</strong>
          <span class="muted" style="font-size: 11px">{{ hit.subtitle }}</span>
        </button>
      </div>
    </div>

    <div v-if="loading" class="empty" style="margin: 26px 0 46px">
      <strong>正在调阅档案</strong>
      LOADING ARCHIVE ENTRY…
    </div>

    <div v-else-if="detail" class="knowledge-layout">
      <aside class="knowledge-aside">
        <div class="class-thumb">
          <img :src="mediaUrl(detail.thumb)" :alt="detail.label" />
          <span class="class-thumb__label">{{ detail.name }} · {{ detail.entries.length }} ENTRIES</span>
        </div>
        <div class="aside-stats">
          <div class="aside-stat">
            <span>类别</span><b>{{ detail.label }}</b>
          </div>
          <div class="aside-stat" v-for="(value, key) in detail.stats" :key="key">
            <span>{{ key }}</span><b>{{ value }}</b>
          </div>
          <div class="aside-stat">
            <span>WIKI 条目</span><b>{{ detail.entries.length }}</b>
          </div>
        </div>
        <div class="notice" style="margin-top: 10px; font-size: 9px; line-height: 1.8">
          {{ overview?.disclaimer }}
        </div>
        <router-link class="btn btn--block" to="/detect" style="margin-top: 10px; box-shadow: none">
          [ 去识别一张 ]
        </router-link>
      </aside>

      <section class="knowledge-main">
        <header class="knowledge-main__head">
          <div>
            <span class="label">ARCHIVE ENTRY / {{ detail.name }}</span>
            <h2 class="knowledge-main__title">{{ detail.label }}</h2>
            <p class="knowledge-main__tagline">{{ detail.tagline }}</p>
            <div class="entry-card__tags" style="margin-top: 9px">
              <span class="tag tag--accent">{{ detail.name }}</span>
              <span class="tag">视检手册</span>
              <span class="tag">参数速查</span>
            </div>
          </div>
          <div class="label" style="text-align: right; line-height: 1.9">
            UPDATED<br />{{ overview?.updated_at || '2026-11-22' }}<br />
            {{ detail.entries.length }} ENTRIES
          </div>
        </header>

        <article
          v-for="(entry, index) in detail.entries"
          :id="entry.id"
          :key="entry.id"
          class="entry-card"
        >
          <div class="entry-card__head">
            <div>
              <span class="entry-card__index">ENTRY {{ String(index + 1).padStart(2, '0') }}</span>
              <h3 class="entry-card__title">{{ entry.title }}</h3>
              <p class="entry-card__sub">{{ entry.subtitle }}</p>
            </div>
            <div class="entry-card__meta">
              <span>{{ entry.era }}</span>
              <span>{{ entry.reading_min }} MIN READ</span>
              <span>{{ detail.name }}</span>
            </div>
          </div>

          <div class="entry-card__body">
            <p class="entry-card__summary">{{ entry.summary }}</p>
            <p v-for="(paragraph, pIndex) in entry.body" :key="pIndex" class="entry-card__text">
              {{ paragraph }}
            </p>

            <div class="entry-card__tags">
              <span v-for="tag in entry.tags" :key="tag" class="tag">{{ tag }}</span>
            </div>

            <div class="entry-specs">
              <div class="entry-specs__row" v-for="(value, key) in entry.specs" :key="key">
                <span>{{ key }}</span>
                <b>{{ value }}</b>
              </div>
            </div>

            <div class="entry-card__foot">
              <span>SOURCE / 参考</span>
              <a class="link-invert" :href="entry.source?.url" target="_blank" rel="noreferrer">
                {{ entry.source?.name || 'Wikipedia' }} ↗
              </a>
            </div>
          </div>
        </article>
      </section>
    </div>

    <div v-else-if="!loading" class="empty" style="margin: 26px 0 46px">
      <strong>档案为空</strong>
      无法读取知识库，请确认后端已启动
    </div>
  </main>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, mediaUrl } from '../../lib/api'
import { toastError } from '../../lib/toast'

const route = useRoute()
const router = useRouter()

const overview = ref(null)
const detail = ref(null)
const loading = ref(false)
const query = ref('')
const searching = ref(false)
const searchHits = ref([])
const searchTarget = ref(null)

const activeName = computed(() => detail.value?.name || route.query.class || '')

async function loadOverview() {
  try {
    overview.value = await api('/knowledge')
    const requested = String(route.query.class || '')
    const exists = overview.value.classes.some((row) => row.name === requested)
    const name = exists ? requested : overview.value.classes[0]?.name
    if (name) await openClass(name, !exists)
  } catch (err) {
    toastError(err.message || '知识库加载失败')
  }
}

async function loadDetail(name) {
  if (!name) return
  loading.value = true
  try {
    detail.value = await api(`/knowledge/${encodeURIComponent(name)}`)
  } catch (err) {
    detail.value = null
    toastError(err.message || '档案读取失败')
  } finally {
    loading.value = false
  }
}

async function openClass(name, replaceRoute = true) {
  if (!name) return
  if (replaceRoute && route.query.class !== name) {
    await router.replace({ query: { ...route.query, class: name } })
  }
  if (detail.value?.name !== name) await loadDetail(name)
}

watch(
  () => route.query.class,
  (name) => {
    if (name && name !== detail.value?.name) loadDetail(name)
  },
)

async function runSearch() {
  if (!query.value) {
    clearSearch()
    return
  }
  searching.value = true
  try {
    const data = await api('/knowledge/search', { params: { q: query.value, limit: 30 } })
    searchHits.value = data.hits || []
    if (!searchHits.value.length) toastError('没有匹配的条目，换个关键词试试')
  } catch (err) {
    toastError(err.message || '检索失败')
  } finally {
    searching.value = false
  }
}

function clearSearch() {
  query.value = ''
  searchHits.value = []
  searchTarget.value = null
}

async function jumpTo(hit) {
  await openClass(hit.class)
  await nextTick()
  const el = document.getElementById(hit.id)
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    el.style.outline = '2px solid var(--accent)'
    window.setTimeout(() => {
      el.style.outline = ''
    }, 1600)
  }
}

onMounted(loadOverview)
</script>
