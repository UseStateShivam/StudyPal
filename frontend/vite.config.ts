import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const SPA_ROUTES = [
  'login',
  'dashboard',
  'courses',
  'topics',
  'search',
  'quiz',
  'progress',
  'recommendations',
]

function spaRouteHtmlPlugin(): Plugin {
  return {
    name: 'spa-route-html-fallback',
    closeBundle() {
      const rootDir = path.dirname(fileURLToPath(import.meta.url))
      const distDir = path.resolve(rootDir, 'dist')
      const indexFile = path.join(distDir, 'index.html')
      if (!fs.existsSync(indexFile)) return
      const html = fs.readFileSync(indexFile, 'utf-8')
      for (const route of SPA_ROUTES) {
        fs.writeFileSync(path.join(distDir, `${route}.html`), html, 'utf-8')
        const subDir = path.join(distDir, route)
        fs.mkdirSync(subDir, { recursive: true })
        fs.writeFileSync(path.join(subDir, 'index.html'), html, 'utf-8')
      }
    },
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), spaRouteHtmlPlugin()],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
