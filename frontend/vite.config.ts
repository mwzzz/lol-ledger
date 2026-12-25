import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vite'

const apiTarget = process.env.VITE_API_TARGET || 'http://127.0.0.1:8010'

/** 开发期镜像线上 nginx：根路径给 jiguang 官网，/events 给赛事页，/honors 给荣誉榜页，/?t= 旧专属链接 302 到 /p，其余走 SPA */
function jiguangSite(): Plugin {
  const indexFile = fileURLToPath(new URL('../jiguang/index.html', import.meta.url))
  const eventsFile = fileURLToPath(new URL('../jiguang/events.html', import.meta.url))
  const honorsFile = fileURLToPath(new URL('../jiguang/honors.html', import.meta.url))
  const posterFile = fileURLToPath(new URL('../jiguang/event-poster.jpg', import.meta.url))
  const horseDir = fileURLToPath(new URL('../jiguang/horse-icons', import.meta.url))
  return {
    name: 'jiguang-site',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = new URL(req.url || '/', 'http://localhost')
        if (url.pathname === '/event-poster.jpg') {
          res.setHeader('Content-Type', 'image/jpeg')
          res.end(readFileSync(posterFile))
          return
        }
        if (url.pathname.startsWith('/horse-icons/') && url.pathname.endsWith('.png')) {
          if (url.search) return next()
          const fname = url.pathname.slice('/horse-icons/'.length)
          if (/^[a-z-]+\.png$/.test(fname)) {
            res.setHeader('Content-Type', 'image/png')
            res.end(readFileSync(`${horseDir}/${fname}`))
            return
          }
        }
        if (url.pathname === '/events' || url.pathname === '/events/' || url.pathname === '/events.html') {
          res.setHeader('Content-Type', 'text/html; charset=utf-8')
          res.end(readFileSync(eventsFile))
          return
        }
        if (url.pathname === '/honors' || url.pathname === '/honors/' || url.pathname === '/honors.html') {
          res.setHeader('Content-Type', 'text/html; charset=utf-8')
          res.end(readFileSync(honorsFile))
          return
        }
        if (url.pathname !== '/' && url.pathname !== '/index.html') return next()
        if (url.searchParams.has('t')) {
          res.statusCode = 302
          res.setHeader('Location', `/p${url.search}`)
          res.end()
          return
        }
        res.setHeader('Content-Type', 'text/html; charset=utf-8')
        res.end(readFileSync(indexFile))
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
