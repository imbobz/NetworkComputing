import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// Cross-origin isolation enables multi-threaded WebAssembly for on-device inference.
// Production sets the same headers in web/Caddyfile.
const isolation = {
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Embedder-Policy': 'require-corp',
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'apple-touch-icon.png'],
      workbox: {
        // Never let the service worker answer API navigations with the app shell.
        navigateFallbackDenylist: [/^\/api\//],
        // The ONNX runtime's WebAssembly (~25 MB) is only fetched if on-device mode is used.
        globIgnores: ['**/*.wasm'],
        runtimeCaching: [
          {
            // Versioned URL (?v=<hash>): a cached model is valid forever, and works offline.
            urlPattern: ({ url }) => url.pathname === '/api/model/file',
            handler: 'CacheFirst',
            options: { cacheName: 'model', expiration: { maxEntries: 2 } },
          },
          {
            // Labels and model URL, so on-device mode can start without the server.
            urlPattern: ({ url }) => url.pathname === '/api/model',
            handler: 'NetworkFirst',
            options: { cacheName: 'model-info', networkTimeoutSeconds: 3 },
          },
          {
            urlPattern: ({ url }) => url.pathname.endsWith('.wasm'),
            handler: 'CacheFirst',
            options: { cacheName: 'wasm', expiration: { maxEntries: 4 } },
          },
        ],
      },
      manifest: {
        name: 'Object Detection',
        short_name: 'Detection',
        description: 'Real-time AI object detection from your camera or a photo',
        lang: 'en',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        orientation: 'any',
        background_color: '#0b0d12',
        theme_color: '#0b0d12',
        icons: [
          { src: 'pwa-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512.png', sizes: '512x512', type: 'image/png' },
          {
            src: 'pwa-maskable-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      // Lets you test installation with `npm run dev`.
      devOptions: { enabled: true },
    }),
  ],
  // Workers are ES modules, so the detector worker can lazy-load ONNX Runtime.
  worker: { format: 'es' },
  // ONNX Runtime locates its .wasm files relative to its own module: don't pre-bundle it.
  optimizeDeps: { exclude: ['onnxruntime-web'] },
  server: {
    host: true, // reachable from a phone on the local network
    allowedHosts: true, // required behind a tunnel (cloudflared, ngrok)
    headers: isolation,
    // In dev the API runs separately (`uv run server`): same path as in production.
    proxy: {
      '/api': { target: process.env.API_URL ?? 'http://localhost:8080', ws: true },
    },
  },
  preview: { headers: isolation },
})
