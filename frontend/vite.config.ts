import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// 后端地址可通过环境变量覆盖：
//   默认 http://127.0.0.1:8000
//   本机若 8000 被占用（例如 Docker Desktop），先设 QMS_API_TARGET 再启动
//   PowerShell:  $env:QMS_API_TARGET="http://127.0.0.1:8033"
const apiTarget = process.env.QMS_API_TARGET || 'http://127.0.0.1:8000'

// 开发期通过代理转发到 Django，避免跨域配置
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
      '/media': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
