import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins: [vue()],
  envDir: '..',
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': process.env.DJANGO_DEV_URL || 'http://127.0.0.1:8000' },
  },
})
