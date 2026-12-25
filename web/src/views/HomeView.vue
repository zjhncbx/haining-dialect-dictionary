<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, ApiError } from '../api'
import { ui, zh } from '../store'
import type { CharacterSummary, Dictionary } from '../types'

const route = useRoute()
const router = useRouter()
const dict = ref<Dictionary | null>(null)
const results = ref<CharacterSummary[]>([])
const total = ref(0)
const page = ref(1)
const error = ref('')
const loading = ref(false)

async function load() {
  const q = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  ui.query = q
  if (!q) {
    results.value = []
    total.value = 0
    error.value = ''
    return
  }
  loading.value = true
  error.value = ''
  try {
    const data = await api.search(q, page.value)
    results.value = data.results
    total.value = data.count
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '检索失败，请稍后重试'
    results.value = []
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    const res = await api.dictionaries()
    dict.value = res.results[0] || null
  } catch {
    // 简介可缺
  }
  await load()
})

watch(() => route.query.q, () => { page.value = 1; load() })
</script>

<template>
  <main class="home">
    <section class="card hero-home">
      <h1>海宁吴语辞典</h1>
      <p v-if="dict" class="intro">{{ zh(dict.intro_t, dict.intro_s) }}</p>
      <p class="hint">按字头检索（繁体、简体都可以）：例如「乾」「干」「坎」「倷」「劳碌」</p>
    </section>

    <section v-if="error" class="card err">{{ error }}</section>

    <section v-else-if="ui.query" class="card results">
      <div class="block-h">
        <h2>检索结果</h2>
        <span class="cnt">「{{ ui.query }}」共 {{ total }} 条</span>
      </div>
      <p v-if="loading" class="hint">检索中…</p>
      <p v-else-if="!results.length" class="hint">无结果</p>
      <ul v-else class="hits">
        <li v-for="r in results" :key="r.character_id">
          <RouterLink :to="`/char/${r.character_id}`" class="hit">
            <span class="head serif">{{ r.char_key }}</span>
            <span v-if="r.char_key_s && r.char_key_s !== r.char_key" class="sub">（{{ r.char_key_s }}）</span>
            <span class="meta">{{ r.section_name || (r.character_type === '单字' ? '单字' : '多字') }}</span>
            <span class="meta">{{ r.pron_count }} 条读音</span>
            <span v-if="r.first_meaning_t || r.first_meaning_s" class="def">
              {{ zh(r.first_meaning_t || '', r.first_meaning_s || '') }}
            </span>
          </RouterLink>
        </li>
      </ul>
      <div v-if="total > 20" class="pager">
        <button :disabled="page <= 1" @click="page--; load()">上一页</button>
        <span>第 {{ page }} 页</span>
        <button :disabled="page * 20 >= total" @click="page++; load()">下一页</button>
      </div>
    </section>
  </main>
</template>

<style scoped>
.home { max-width: 980px; margin: 0 auto; padding: 32px 28px 80px; display: grid; gap: 18px; }
.hero-home { padding: 34px 36px; }
.hero-home h1 { font-size: 34px; font-family: var(--serif); margin: 0 0 10px; }
.hero-home .intro { font-size: 14px; color: var(--ink3); margin: 0 0 14px; line-height: 1.8; }
.hero-home .hint, .hint { font-size: 12.5px; color: var(--muted); margin: 0; }
.results { padding: 20px 26px 26px; }
.hits { list-style: none; margin: 0; padding: 0; }
.hit { display: flex; align-items: baseline; gap: 10px; padding: 12px 4px; border-bottom: 1px dashed var(--line2); text-decoration: none; color: inherit; }
.hit:hover { color: var(--blue-d); }
.hit .head { font-size: 24px; font-weight: 700; }
.hit .sub { font-size: 13px; color: var(--muted); }
.hit .meta { font-size: 11px; color: var(--muted); background: var(--bg2); border-radius: 4px; padding: 2px 7px; }
.hit .def { margin-left: auto; font-size: 13px; color: var(--ink3); }
.err { padding: 18px 24px; color: #b91c1c; }
.pager { display: flex; gap: 12px; align-items: center; justify-content: center; margin-top: 16px; font-size: 12px; color: var(--muted); }
.pager button { padding: 4px 12px; border: 1px solid var(--line2); background: #fff; border-radius: 5px; cursor: pointer; }
</style>
