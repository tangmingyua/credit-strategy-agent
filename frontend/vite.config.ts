import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// 本地开发把浏览器请求转到 FastAPI，避免浏览器跨域。前端不得直连数据库。
const apiTarget = 'http://127.0.0.1:8000'

const proxy = {
  '/health': { target: apiTarget, changeOrigin: true },
  '/ready': { target: apiTarget, changeOrigin: true },
  '/tools': { target: apiTarget, changeOrigin: true },
  '/harness': { target: apiTarget, changeOrigin: true },
  '/strategies': { target: apiTarget, changeOrigin: true },
}

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy,
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
    proxy,
  },
})
