import { createRouter, createWebHashHistory, createWebHistory } from 'vue-router'
import HomeView from './views/HomeView.vue'
import EntryView from './views/EntryView.vue'

// GitHub Pages 没有 SPA 回退，静态预览用 hash 路由；正式部署仍是正常路径
const history =
  import.meta.env.VITE_DATA_MODE === 'static'
    ? createWebHashHistory()
    : createWebHistory(import.meta.env.BASE_URL)

export const router = createRouter({
  history,
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/char/:id', name: 'entry', component: EntryView, props: true },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
