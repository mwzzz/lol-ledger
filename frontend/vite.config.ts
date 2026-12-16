import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vite'

const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:8010'

/** 开发期镜像线上 nginx：根路径给 jiguang 官网，/?t= 旧专属链接 302 到 /p，其余走 SPA */
function jiguangSite(): Plugin {
  const siteFile = fileURLToPath(new URL('../jiguang/index.html', import.meta.url))
  return {
    name: 'jiguang-site',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = new URL(req.url || '/', 'http://localhost')
        if (url.pathname !== '/' && url.pathname !== '/index.html') return next()
        if (url.searchParams.has('t')) {
          res.statusCode = 302
          res.setHeader('Location', `/p${url.search}`)
          res.end()
          return
        }
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(readFileSync(siteFile))
      })
    },
  }
}

export default defineConfig({
  plugins: [vue(), jiguangSite()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    chunkSizeWarningLimit: 1200,
  },
})
