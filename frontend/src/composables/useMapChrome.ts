import { onBeforeUnmount, ref } from 'vue'
import L from 'leaflet'
import { useI18n } from 'vue-i18n'
import { useGeolocation } from '@/composables/useGeolocation'

/**
 * Mobile-friendly behaviour shared by every Leaflet map in the app, without a
 * plugin dependency:
 *
 *  - Gesture handling (touch-first devices only): one finger scrolls the PAGE,
 *    two fingers pan/zoom the map. Leaflet's own TouchZoom already pans while
 *    pinching, so all we do is switch one-finger dragging off — Leaflet then
 *    drops `touch-action: none` and the browser scrolls normally. A one-finger
 *    drag over the map shows a short hint. In fullscreen, where there is no
 *    page to scroll, one-finger dragging comes back.
 *  - "Mi ubicación" control (one-shot fix via useGeolocation; blue dot).
 *  - Fullscreen toggle. Pseudo-fullscreen (fixed, full viewport) rather than
 *    the Fullscreen API, which iPhone Safari lacks. The container is moved
 *    under <body> while active, so no ancestor's stacking context, overflow or
 *    transform can trap it; Esc exits.
 *
 * Call in setup; hand the map to attach() once created and call detach()
 * before map.remove() (also done automatically on unmount).
 */
export interface MapChromeOptions {
  locate?: boolean
  fullscreen?: boolean
  gestureHandling?: boolean
  /**
   * Called with the fix ([lat, lng]) after "Mi ubicación" succeeds. A picker
   * map uses it to move its pin there (and emit the new point) instead of
   * only panning the view.
   */
  onLocated?: (latlng: [number, number]) => void
}

const ICON_LOCATE =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path stroke-linecap="round" d="M12 2v3m0 14v3M2 12h3m14 0h3"/><circle cx="12" cy="12" r="7"/></svg>'
const ICON_EXPAND =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>'
const ICON_COLLAPSE =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg>'

/** Touch-first device (phone/tablet), not a laptop that merely has a touchscreen. */
export function isTouchFirst(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
  return window.matchMedia('(hover: none) and (pointer: coarse)').matches
}

export function useMapChrome(options: MapChromeOptions = {}) {
  const { locate = true, fullscreen = true, gestureHandling = true, onLocated } = options
  const { t } = useI18n()
  const geo = useGeolocation()
  const isFullscreen = ref(false)

  let map: L.Map | null = null
  let hintEl: HTMLDivElement | null = null
  let hintTimer: ReturnType<typeof setTimeout> | null = null
  let positionMarker: L.CircleMarker | null = null
  let fsButton: HTMLAnchorElement | null = null
  let placeholder: Comment | null = null
  let touchFirst = false
  const controls: L.Control[] = []
  const cleanups: Array<() => void> = []

  function showHint(text: string, ms = 1500) {
    if (!hintEl) return
    hintEl.textContent = text
    hintEl.classList.add('is-visible')
    if (hintTimer) clearTimeout(hintTimer)
    hintTimer = setTimeout(() => hintEl?.classList.remove('is-visible'), ms)
  }

  function hideHint() {
    if (hintTimer) clearTimeout(hintTimer)
    hintTimer = null
    hintEl?.classList.remove('is-visible')
  }

  function makeButton(container: HTMLElement, label: string, icon: string, onClick: () => void) {
    const a = L.DomUtil.create('a', 'hp-map-btn', container) as HTMLAnchorElement
    a.href = '#'
    a.setAttribute('role', 'button')
    a.title = label
    a.setAttribute('aria-label', label)
    a.innerHTML = icon
    L.DomEvent.disableClickPropagation(a)
    L.DomEvent.on(a, 'click', (e) => {
      L.DomEvent.preventDefault(e)
      onClick()
    })
    return a
  }

  function addControl(build: (container: HTMLElement) => void) {
    if (!map) return
    const Ctl = L.Control.extend({
      onAdd() {
        const container = L.DomUtil.create('div', 'leaflet-bar leaflet-control')
        build(container)
        return container
      },
    })
    const ctl = new Ctl({ position: 'topleft' })
    ctl.addTo(map)
    controls.push(ctl)
  }

  // ---- gesture handling ----------------------------------------------------

  function setupGestures(m: L.Map) {
    touchFirst = isTouchFirst()
    if (!touchFirst) return
    m.dragging.disable()
    const el = m.getContainer()
    const onMove = (e: TouchEvent) => {
      if (isFullscreen.value) return
      if (e.touches.length === 1) showHint(t('map.twoFingerHint'))
      else hideHint()
    }
    const onEnd = () => {
      if (!isFullscreen.value) setTimeout(hideHint, 600)
    }
    el.addEventListener('touchmove', onMove, { passive: true })
    el.addEventListener('touchend', onEnd, { passive: true })
    cleanups.push(() => {
      el.removeEventListener('touchmove', onMove)
      el.removeEventListener('touchend', onEnd)
    })
  }

  // ---- locate ---------------------------------------------------------------

  function setupLocate() {
    addControl((container) => {
      const btn = makeButton(container, t('map.myLocation'), ICON_LOCATE, async () => {
        if (!map || btn.classList.contains('is-busy')) return
        btn.classList.add('is-busy')
        try {
          const [lng, lat] = await geo.getCurrent()
          if (!map) return
          const latlng: [number, number] = [lat, lng]
          if (positionMarker) positionMarker.setLatLng(latlng)
          else
            positionMarker = L.circleMarker(latlng, {
              radius: 8,
              color: '#2563eb',
              fillColor: '#3b82f6',
              fillOpacity: 0.9,
              weight: 3,
            }).addTo(map)
          map.setView(latlng, Math.max(map.getZoom(), 16))
          onLocated?.(latlng)
        } catch {
          showHint(t('map.locationError'), 2500)
        } finally {
          btn.classList.remove('is-busy')
        }
      })
    })
  }

  // ---- fullscreen -------------------------------------------------------------

  const onKeydown = (e: KeyboardEvent) => {
    if (e.key === 'Escape' && isFullscreen.value) setFullscreen(false)
  }

  function setFullscreen(on: boolean) {
    if (!map || on === isFullscreen.value) return
    const el = map.getContainer()
    if (on) {
      placeholder = document.createComment('map-fullscreen')
      el.parentNode?.insertBefore(placeholder, el)
      document.body.appendChild(el)
      el.classList.add('hp-map-fullscreen')
      document.documentElement.classList.add('hp-map-fs-open')
      document.addEventListener('keydown', onKeydown)
      if (touchFirst) map.dragging.enable()
      hideHint()
    } else {
      el.classList.remove('hp-map-fullscreen')
      if (placeholder?.parentNode) placeholder.parentNode.replaceChild(el, placeholder)
      placeholder = null
      document.documentElement.classList.remove('hp-map-fs-open')
      document.removeEventListener('keydown', onKeydown)
      if (touchFirst) map.dragging.disable()
    }
    isFullscreen.value = on
    if (fsButton) {
      const label = on ? t('map.exitFullscreen') : t('map.fullscreen')
      fsButton.title = label
      fsButton.setAttribute('aria-label', label)
      fsButton.setAttribute('aria-pressed', on ? 'true' : 'false')
      fsButton.innerHTML = on ? ICON_COLLAPSE : ICON_EXPAND
    }
    // The container changed size: let Leaflet re-measure after layout.
    requestAnimationFrame(() => map?.invalidateSize())
  }

  function setupFullscreen() {
    addControl((container) => {
      fsButton = makeButton(container, t('map.fullscreen'), ICON_EXPAND, () =>
        setFullscreen(!isFullscreen.value)
      )
      fsButton.setAttribute('aria-pressed', 'false')
    })
  }

  // ---- lifecycle --------------------------------------------------------------

  function attach(m: L.Map) {
    detach()
    map = m
    hintEl = L.DomUtil.create('div', 'hp-map-hint', m.getContainer()) as HTMLDivElement
    hintEl.setAttribute('aria-hidden', 'true')
    if (gestureHandling) setupGestures(m)
    if (locate) setupLocate()
    if (fullscreen) setupFullscreen()
  }

  function detach() {
    if (!map) return
    setFullscreen(false)
    cleanups.splice(0).forEach((fn) => fn())
    controls.splice(0).forEach((c) => c.remove())
    positionMarker?.remove()
    positionMarker = null
    hintEl?.remove()
    hintEl = null
    if (hintTimer) clearTimeout(hintTimer)
    hintTimer = null
    fsButton = null
    map = null
  }

  onBeforeUnmount(detach)

  return { attach, detach, isFullscreen, setFullscreen }
}
