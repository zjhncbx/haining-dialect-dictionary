<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'
import { ui, zh } from './store'

const route = useRoute()
const router = useRouter()
const dictName = ref('海宁吴语辞典')
const isPreview = import.meta.env.VITE_DATA_MODE === 'static'
const showLogin = isPreview && ['127.0.0.1', 'localhost'].includes(location.hostname)

let searchTimer: ReturnType<typeof setTimeout> | undefined
let composing = false

function clearSearchTimer() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = undefined
}

function goSearch() {
  clearSearchTimer()
  const q = ui.query.trim()
  router.replace(q ? { path: '/', query: { q } } : { path: '/' })
}

function scheduleSearch() {
  if (composing) return
  clearSearchTimer()
  searchTimer = setTimeout(goSearch, 250)
}

function onCompositionStart() {
  composing = true
  clearSearchTimer()
}

function onCompositionEnd() {
  composing = false
  scheduleSearch()
}

onMounted(async () => {
  try {
    const res = await api.dictionaries()
    if (res.results.length) dictName.value = zh(res.results[0].name_t, res.results[0].name_s)
  } catch {
    // 顶栏名称降级为默认
  }
  if (typeof route.query.q === 'string') ui.query = route.query.q
})

function submit() {
  if (!composing) goSearch()
}
</script>

<template>
  <div v-if="isPreview" class="demo-bar">
    <b>只读预览</b> · 当前展示真实条目快照，录入与审核尚未开放
    <a v-if="showLogin" href="/login.html" style="margin-left:12px; color:#93c5fd; text-decoration:underline">协作登录</a>
  </div>
  <header class="topbar">
    <div class="topbar-in">
      <RouterLink to="/" class="brand" style="text-decoration: none; color: inherit">{{ dictName }}</RouterLink>
      <form v-show="route.path !== '/'" class="search" @submit.prevent="submit" style="flex: 1; max-width: 420px">
        <input
          v-model="ui.query"
          type="search"
          placeholder="输入字头检索，如 乾 / 干 / 劳碌"
          autocomplete="off"
          @input="scheduleSearch"
          @compositionstart="onCompositionStart"
          @compositionend="onCompositionEnd"
        />
      </form>
      <div class="tools">
        <div class="seg" id="tsSeg">
          <button :class="{ on: ui.mode === 't' }" @click="ui.mode = 't'">繁體</button>
          <button :class="{ on: ui.mode === 's' }" @click="ui.mode = 's'">简体</button>
        </div>
      </div>
    </div>
  </header>
  <RouterView />
</template>
