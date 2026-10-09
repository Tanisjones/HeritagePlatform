import L from 'leaflet'
import { prefersReducedMotion } from '@/utils/a11y'

/**
 * prefers-reduced-motion for Leaflet: no zoom/fade/marker animations and no
 * pan inertia on maps created after this module loads. Imported for its side
 * effect by every map component.
 */
if (prefersReducedMotion()) {
  L.Map.mergeOptions({
    zoomAnimation: false,
    fadeAnimation: false,
    markerZoomAnimation: false,
    inertia: false,
  })
}
