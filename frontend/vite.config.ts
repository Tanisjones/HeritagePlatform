import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'
import { VitePWA } from 'vite-plugin-pwa'

// https://vite.dev/config/
export default defineConfig({
  define: {
    // vue-i18n v9 otherwise compiles every message with `new Function`, which a
    // CSP without 'unsafe-eval' blocks (docker/frontend/nginx.conf). JIT mode
    // interprets the message AST instead — same output, no eval.
    __INTLIFY_JIT_COMPILATION__: true,
  },
  plugins: [
    vue(),
    VitePWA({
      strategies: 'injectManifest',
      srcDir: 'src/sw',
      filename: 'service-worker.js',
      injectManifest: {
        swSrc: 'src/sw/service-worker.js',
        // The lazily loaded ECharts chunk (inquiry visualizations, ~200 kB
        // gzip) is not part of the app shell: precaching it would make every
        // install download it. Offline, VizRenderer still shows the data table.
        globIgnores: ['**/node_modules/**/*', '**/echartsSetup-*.js'],
      },
      // A static manifest lives in public/manifest.json and is linked manually
      // from index.html, so the plugin must not generate or inject its own.
      manifest: false,
      injectRegister: null,
      registerType: 'autoUpdate',
      devOptions: {
        enabled: true,
        type: 'module',
      },
    }),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  }
})
