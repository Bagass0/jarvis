import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// En dev, les appels /api sont redirigés vers le backend FastAPI (Docker, port 8000).
// En prod, c'est nginx qui joue ce rôle (voir nginx.conf).
export default defineConfig({
  plugins: [react()],
  // MUI + Markdown pèsent ~250 Ko gzip : acceptable pour une app locale.
  build: { chunkSizeWarningLimit: 1000 },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
});
