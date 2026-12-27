import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// En développement, /api est relayé vers Django : même origine → cookies de session + CSRF.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: process.env.VITE_API_TARGET ?? 'http://localhost:8000', changeOrigin: false },
      '/admin': { target: process.env.VITE_API_TARGET ?? 'http://localhost:8000', changeOrigin: false },
    },
  },
})
