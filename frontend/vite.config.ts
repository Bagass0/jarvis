import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// En dev, les appels /api sont redirigés vers le backend FastAPI :
//  - dans Docker (docker-compose.yml) : http://backend:8000 (via API_PROXY_TARGET)
//  - lancé directement sur le Mac (npm run dev) : http://localhost:8000
// En prod, c'est nginx qui joue ce rôle (voir nginx.conf).
const apiTarget = process.env.API_PROXY_TARGET ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [react()],
  // MUI + Markdown pèsent ~250 Ko gzip : acceptable pour une app locale.
  build: { chunkSizeWarningLimit: 1000 },
  server: {
    port: 5173,
    // Dans Docker sur Mac, les événements de modification de fichiers ne traversent pas toujours
    // le volume monté : on scrute les fichiers (VITE_USE_POLLING=true, cf. docker-compose.yml).
    watch: process.env.VITE_USE_POLLING === 'true' ? { usePolling: true, interval: 300 } : undefined,
    proxy: {
      '/api': { target: apiTarget, changeOrigin: true },
    },
  },
});
