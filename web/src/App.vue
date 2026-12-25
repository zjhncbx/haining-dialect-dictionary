<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'
import { ui, zh } from './store'

const route = useRoute()
const router = useRouter()
const dictName = ref('海宁吴语辞典')
const isPreview = import.meta.env.VITE_DATA_MODE === 'static'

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
  const q = ui.query.trim()
  router.push(q ? { path: '/', query: { q } } : { path: '/' })
}
</script>

<template>
  <div v-if="isPreview" class="demo-bar">
    <b>只读预览</b> · 当前展示真实条目快照，录入与审核尚未开放
  </div>
  <header class="topbar">
    <div class="topbar-in">
      <RouterLink to="/" class="brand" style="text-decoration: none; color: inherit">{{ dictName }}</RouterLink>
      <form class="search" @submit.prevent="submit" style="flex: 1; max-width: 420px">
        <input v-model="ui.query" type="text" placeholder="输入字头检索，如 乾 / 干 / 劳碌" />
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
