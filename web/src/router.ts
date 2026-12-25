import { createRouter, createWebHistory } from 'vue-router'
import HomeView from './views/HomeView.vue'
import EntryView from './views/EntryView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/char/:id', name: 'entry', component: EntryView, props: true },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
