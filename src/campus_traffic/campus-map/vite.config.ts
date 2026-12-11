import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => ({
  base: mode === 'task' ? './' : '/',
  plugins: [vue()],
  build: { copyPublicDir: mode !== 'task' },
}))
