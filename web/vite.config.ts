import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  // 静态预览发布在 GitHub Pages 子路径，正式版用 / 或反向代理下的子路径
  const env = loadEnv(mode, '.', 'VITE_')
  return {
    base: env.VITE_BASE || '/',
    plugins: [vue()],
    server: {
      port: 5173,
      proxy: {
        '/api': 'http://127.0.0.1:8000',
      },
    },
  }
})
