import { defineConfig, loadEnv } from 'vite'
import type { Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import { copyFileSync, mkdirSync, existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

// 版式设计稿 / 内容数据架构页（单文件、无外部依赖）放在仓库 docs/design，
// 构建时原样拷进产物 design/，这样静态预览站点同一入口下也能打开：
//   /design/entry-page.html、/design/data-architecture.html
// 不在仓库里存第二份副本，docs/design 始终是唯一来源。
const DESIGN_DIR = resolve(dirname(fileURLToPath(import.meta.url)), '../docs/design')
const DESIGN_FILES = ['entry-page.html', 'data-architecture.html']

function copyDesignPages(): Plugin {
  let root = ''
  let outDir = ''
  return {
    name: 'copy-design-pages',
    apply: 'build',
    configResolved(cfg) {
      root = cfg.root
      outDir = cfg.build.outDir
    },
    closeBundle() {
      const dest = resolve(root, outDir, 'design')
      mkdirSync(dest, { recursive: true })
      for (const f of DESIGN_FILES) {
        const src = resolve(DESIGN_DIR, f)
        if (!existsSync(src)) throw new Error(`design page missing: ${src}`)
        copyFileSync(src, resolve(dest, f))
      }
    },
  }
}

export default defineConfig(({ mode }) => {
  // 静态预览发布在 GitHub Pages 子路径，正式版用 / 或反向代理下的子路径
  const env = loadEnv(mode, '.', 'VITE_')
  return {
    base: env.VITE_BASE || '/',
    plugins: [vue(), copyDesignPages()],
    server: {
      port: 5173,
      proxy: {
        '/api': 'http://127.0.0.1:8000',
      },
    },
  }
})
