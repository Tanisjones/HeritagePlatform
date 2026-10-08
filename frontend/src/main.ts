import { createApp } from 'vue'
import './style.css'
import App from './App.vue'
import router from './router'
import i18n from './i18n'
import { pinia } from './pinia'
import { registerSW } from 'virtual:pwa-register'
import { useOutboxStore } from './stores/outbox'
import { installSessionExpiryHandler } from './router/sessionExpiry'

const app = createApp(App)

app.use(pinia)
app.use(router)
// An expired JWT (401) resets the auth store, not just localStorage.
installSessionExpiryHandler(router, pinia)
app.use(i18n)
app.mount('#app')

// Contribution outbox (Fase 1): replay drafts saved offline on start-up, on
// reconnect and after sign-in — from any page, not only /contribute.
useOutboxStore(pinia).init()

// Register the service worker (offline app shell, cached API/media/tiles).
// Offline contributions are NOT the SW's job any more — see stores/outbox.ts.
// autoUpdate is configured in vite.config.ts, so new versions activate on the
// next navigation without a manual prompt.
registerSW({ immediate: true })
