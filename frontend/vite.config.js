import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Geliştirme: `npm run dev` -> http://localhost:5173 ; API ve WebSocket localhost:8000'e yönlendirilir.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
})
