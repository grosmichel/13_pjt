import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins: [vue()],
  // 환경 변수는 프로젝트 최상단 .env 에서 읽는다 (VITE_ 접두사만 노출).
  envDir: '..',
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': process.env.DJANGO_DEV_URL || 'http://127.0.0.1:8000' },
  },
})
