<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, ApiError } from '../api'
import { ui, zh } from '../store'
import type { CharacterSummary } from '../types'

const route = useRoute()
const router = useRouter()
const scope = ref<'entry' | 'meaning'>(route.query.scope === 'meaning' ? 'meaning' : 'entry')
const results = ref<CharacterSummary[]>([])
const total = ref(0)
const page = ref(1)
const error = ref('')
const loading = ref(false)
const searchedQuery = ref('')

let searchTimer: ReturnType<typeof setTimeout> | undefined
let requestSeq = 0
let composing = false

function routeQuery() {
  return typeof route.query.q === 'string' ? route.query.q.trim() : ''
}

function clearTimer() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = undefined
}

function resetResults() {
  results.value = []
  total.value = 0
  error.value = ''
  searchedQuery.value = ''
  loading.value = false
}

async function runSearch(q = routeQuery(), targetPage = page.value) {
  const seq = ++requestSeq
  if (!q) {
    resetResults()
    return
  }

  loading.value = true
  error.value = ''
  try {
    const data = await api.search(q, targetPage, scope.value)
    if (seq !== requestSeq) return
    results.value = data.results
    total.value = data.count
    searchedQuery.value = q
  } catch (e) {
    if (seq !== requestSeq) return
    error.value = e instanceof ApiError ? e.message : '检索失败，请稍后重试'
    results.value = []
    searchedQuery.value = q
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function routeWith(q: string) {
  const query: Record<string, string> = {}
  if (q) query.q = q
  if (scope.value === 'meaning') query.scope = 'meaning'
  return { path: '/', query }
}

function scheduleSearch() {
  if (composing) return
  clearTimer()
  const q = ui.query.trim()
  if (!q) {
    resetResults()
    if (route.query.q !== undefined) router.replace(routeWith(''))
    return
  }

  // 输入阶段先显示“检索中”，避免旧逻辑在按回车前闪出“无结果”。
  requestSeq += 1
  error.value = ''
  loading.value = true
  searchTimer = setTimeout(() => {
    if (q === routeQuery()) void runSearch(q)
    else router.replace(routeWith(q))
  }, 250)
}

function searchNow() {
  if (composing) return
  clearTimer()
  const q = ui.query.trim()
  if (!q) {
    resetResults()
    router.replace(routeWith(''))
    return
  }

  requestSeq += 1
  error.value = ''
  loading.value = true
  if (q === routeQuery()) void runSearch(q)
  else router.replace(routeWith(q))
}

function onCompositionStart() {
  composing = true
  clearTimer()
}

function onCompositionEnd() {
  composing = false
  scheduleSearch()
}

function setScope(next: 'entry' | 'meaning') {
  if (scope.value === next) return
  scope.value = next
  clearTimer()
  void router.replace(routeWith(routeQuery()))
}

function hitMeanings(r: CharacterSummary): string {
  return (r.matched_meanings || []).slice(0, 2).map((m) => zh(m.t, m.s)).join('；')
}

onMounted(async () => {
  ui.query = routeQuery()
  await runSearch()
})

watch(
  () => [route.query.q, route.query.scope],
  () => {
    const next = route.query.scope === 'meaning' ? 'meaning' : 'entry'
    if (scope.value !== next) scope.value = next
    page.value = 1
    const q = routeQuery()
    ui.query = q
    void runSearch(q)
  },
)

onBeforeUnmount(() => {
  clearTimer()
  requestSeq += 1
})
</script>

<template>
  <main class="home">
    <section class="card hero-home">
      <form class="home-search" role="search" @submit.prevent="searchNow">
        <input
          v-model="ui.query"
          type="search"
          :aria-label="scope === 'meaning' ? '检索释义' : '检索条目'"
          :placeholder="scope === 'meaning' ? '输入释义关键词，如 安逸 / 享受' : '输入字头、拼音或其他写法，如 乾 / ke1 / 乐胃'"
          autocomplete="off"
          @input="scheduleSearch"
          @compositionstart="onCompositionStart"
          @compositionend="onCompositionEnd"
        />
      </form>
      <div class="scope-bar">
        <label><input type="radio" name="search-scope" :checked="scope === 'entry'" @change="setScope('entry')" /> 搜条目</label>
        <label><input type="radio" name="search-scope" :checked="scope === 'meaning'" @change="setScope('meaning')" /> 搜释义</label>
        <span class="hint">输入即检索，繁简都可以。</span>
      </div>
    </section>

    <section v-if="error" class="card err">{{ error }}</section>

    <section v-else-if="ui.query" class="card results">
      <div class="block-h">
        <h2>检索结果</h2>
        <span class="scope-tag">{{ scope === 'meaning' ? '搜释义' : '搜条目' }}</span>
        <span class="cnt">「{{ loading ? ui.query : searchedQuery }}」{{ loading ? '检索中…' : `共 ${total} 条` }}</span>
      </div>
      <p v-if="loading" class="hint">正在查找…</p>
      <p v-else-if="!results.length" class="hint">无结果</p>
      <ul v-else class="hits">
        <li v-for="r in results" :key="r.character_id">
          <RouterLink :to="`/char/${r.character_id}`" class="hit">
            <span class="head serif">
              {{ r.char_key }}<sup v-if="r.homoform_count > 1" class="hit-order">[{{ r.homoform_order }}]</sup>
            </span>
            <span v-if="r.char_key_s && r.char_key_s !== r.char_key" class="sub">（{{ r.char_key_s }}）</span>
            <span v-if="r.char_origin_type === '借用字'" class="borrow-badge">借用字</span>
            <span class="meta">{{ r.section_name || (r.character_type === '单字' ? '单字' : '多字') }}</span>
            <span class="meta">{{ r.pron_count }} 条读音</span>
            <span v-if="scope === 'meaning' && r.matched_meanings?.length" class="def hit-def">
              {{ hitMeanings(r) }}
            </span>
            <span v-else-if="r.first_meaning_t || r.first_meaning_s" class="def">
              {{ zh(r.first_meaning_t || '', r.first_meaning_s || '') }}
            </span>
          </RouterLink>
        </li>
      </ul>
      <div v-if="total > 20" class="pager">
        <button :disabled="page <= 1" @click="page--; runSearch(searchedQuery)">上一页</button>
        <span>第 {{ page }} 页</span>
        <button :disabled="page * 20 >= total" @click="page++; runSearch(searchedQuery)">下一页</button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.home { max-width: 980px; margin: 0 auto; padding: 32px 28px 80px; display: grid; gap: 18px; }
.hero-home { padding: 40px 36px 30px; text-align: center; }
.home-search { position: relative; display: flex; gap: 10px; max-width: 640px; margin: 0 auto 14px; }
.scope-bar { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 8px 18px; font-size: 12.5px; color: var(--ink3); }
.scope-bar label { display: inline-flex; align-items: center; gap: 5px; cursor: pointer; user-select: none; }
.scope-bar input[type="radio"] { accent-color: var(--blue); margin: 0; }
.scope-bar .hint { margin-left: 6px; }
.scope-tag { font-size: 11px; color: var(--blue-d); background: var(--blue-bg, #eff6ff); border-radius: 4px; padding: 2px 7px; }
.home-search input {
  flex: 1; min-width: 0; height: 48px; border: 1px solid var(--line); background: #f8fafc;
  border-radius: 12px; padding: 0 18px 0 44px; font-size: 15px; color: var(--ink);
  outline: none; font-family: inherit;
}
.home-search::before {
  content: "⌕"; position: absolute; left: 16px; top: 50%; transform: translateY(-53%);
  color: var(--muted); font-size: 20px; pointer-events: none;
}
.home-search input:focus { border-color: var(--blue-line); background: #fff; box-shadow: 0 0 0 4px rgba(37,99,235,.08); }
.hero-home .hint, .hint { font-size: 12.5px; color: var(--muted); margin: 0; }
.results { padding: 20px 26px 26px; }
.hits { list-style: none; margin: 0; padding: 0; }
.hit { display: flex; align-items: baseline; gap: 10px; padding: 12px 4px; border-bottom: 1px dashed var(--line2); text-decoration: none; color: inherit; }
.hit:hover { color: var(--blue-d); }
.hit .head { font-size: 24px; font-weight: 700; }
.hit-order { margin-left: 2px; font-size: 11px; font-weight: 600; color: var(--blue); vertical-align: super; }
.hit .sub { font-size: 13px; color: var(--muted); }
.borrow-badge { flex: none; font-size: 10.5px; font-weight: 600; color: var(--amber); background: var(--amber-bg); border: 1px solid #fde68a; border-radius: 4px; padding: 0 6px; line-height: 1.7; }
.hit .meta { font-size: 11px; color: var(--muted); background: var(--bg2); border-radius: 4px; padding: 2px 7px; }
.hit .def { margin-left: auto; font-size: 13px; color: var(--ink3); }
.hit .hit-def { color: var(--blue-d); }
.err { padding: 18px 24px; color: #b91c1c; }
.pager { display: flex; gap: 12px; align-items: center; justify-content: center; margin-top: 16px; font-size: 12px; color: var(--muted); }
.pager button { padding: 4px 12px; border: 1px solid var(--line2); background: #fff; border-radius: 5px; cursor: pointer; }

@media (max-width: 640px) {
  .home { padding: 20px 14px 60px; }
  .hero-home { padding: 38px 18px 30px; }
  .hero-home h1 { font-size: 28px; }
  .home-search { margin-inline: 0; }
  .hit { flex-wrap: wrap; }
  .hit .def { width: 100%; margin-left: 0; }
}
</style>
