import { defineConfig, transformWithEsbuild } from 'vite';
import react from '@vitejs/plugin-react';

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    {
      name: 'treat-js-files-as-jsx',
      async transform(code, id) {
        if (!id.match(/src\/.*\.js$/)) return null;
        return transformWithEsbuild(code, id, {
          loader: 'jsx',
          jsx: 'automatic',
        });
      },
    },
    {
      name: 'canteen-order-ws',
      configureServer(server) {
        server.ws.on('canteen:order_transaction', (data) => {
          server.ws.send({
            type: 'custom',
            event: 'canteen:order_transaction',
            data,
          });
        });
      },
    },
    react(),
  ],
  esbuild: {
    loader: 'jsx',
    include: /src\/.*\.[jt]sx?$/,
    exclude: [],
  },
  optimizeDeps: {
    esbuildOptions: {
      loader: {
        '.js': 'jsx',
      },
    },
  },
  build: {
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalizedId = id.replace(/\\/g, '/');
          if (!normalizedId.includes('/node_modules/')) return undefined;

          if (/\/node_modules\/(react|react-dom|react-router-dom)(\/|$)/.test(normalizedId)) {
            return 'vendor-react';
          }
          if (/\/node_modules\/(scheduler|loose-envify|js-tokens|object-assign)(\/|$)/.test(normalizedId)) {
            return 'vendor-react';
          }
          if (normalizedId.includes('/lucide-react/') || normalizedId.includes('/@heroicons/')) {
            return 'vendor-icons';
          }
          if (normalizedId.includes('/recharts/') || normalizedId.includes('/chart.js/')) {
            return 'vendor-charts';
          }
          if (normalizedId.includes('/xlsx/') || normalizedId.includes('/jspdf/')) {
            return 'vendor-exports';
          }
          if (normalizedId.includes('/axios/') || normalizedId.includes('/follow-redirects/') || normalizedId.includes('/proxy-from-env/')) {
            return 'vendor-utils';
          }
          return undefined;
        },
      },
    },
  },
  server: {
    port: 3000,
    host: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'http://127.0.0.1:8000',
        ws: true,
        changeOrigin: true,
      },
    },
  },
});
