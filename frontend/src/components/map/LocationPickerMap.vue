<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import '@/utils/leafletMotion'
import 'leaflet/dist/leaflet.css'
import markerIconUrl from 'leaflet/dist/images/marker-icon.png'
import markerIcon2xUrl from 'leaflet/dist/images/marker-icon-2x.png'
import markerShadowUrl from 'leaflet/dist/images/marker-shadow.png'
import { useMapChrome } from '@/composables/useMapChrome'
import { useI18n } from 'vue-i18n'

/**
 * LocationPickerMap — a single-point map on raw Leaflet, replacing the three
 * @vue-leaflet single-marker maps (contribution wizard, resource editor,
 * heritage detail) so the app has ONE Leaflet stack. In `readonly` mode it just
 * displays the marker; otherwise clicking the map, the "Mi ubicación" control
 * (or, with `draggable`, dragging the pin) moves the marker and emits the
 * new coordinates as `update:latlng` ([lat, lng]).
 */
const props = withDefaults(
  defineProps<{
    /** Marker position in Leaflet order [lat, lng]. */
    latlng: [number, number]
    zoom?: number
    /** Display only — no click-to-set. */
    readonly?: boolean
    /** Also let the user drag the pin (emits on drag end). Ignored when readonly. */
    draggable?: boolean
  }>(),
  { zoom: 13, readonly: false, draggable: false },
)

const emit = defineEmits<{ 'update:latlng': [value: [number, number]] }>()
const { t } = useI18n()

// Fix Leaflet's default marker icon under bundlers (the classic broken-image bug).
const DefaultIcon = L.icon({
  iconUrl: markerIconUrl,
  iconRetinaUrl: markerIcon2xUrl,
  shadowUrl: markerShadowUrl,
  iconSize: [25, 41],
  iconAnchor: [12, 41],
  popupAnchor: [1, -34],
  shadowSize: [41, 41],
})

const mapEl = ref<HTMLElement | null>(null)
let map: L.Map | null = null
let marker: L.Marker | null = null
// "Mi ubicación" in a picker sets the point (moves the pin + emits), like a
// click on the map would; a read-only map only pans to show where you are.
const chrome = useMapChrome({
  onLocated: (latlng) => {
    if (props.readonly || !marker) return
    marker.setLatLng(latlng)
    emit('update:latlng', latlng)
  },
})

function init() {
  if (!mapEl.value || map) return
  map = L.map(mapEl.value, { zoomControl: true }).setView(props.latlng, props.zoom)
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    maxZoom: 19,
  }).addTo(map)
  const canDrag = props.draggable && !props.readonly
  marker = L.marker(props.latlng, { icon: DefaultIcon, draggable: canDrag, autoPan: canDrag, title: t('a11y.locationMarker'), alt: t('a11y.locationMarker') }).addTo(map)
  chrome.attach(map)

  if (canDrag) {
    marker.on('dragend', () => {
      const p = marker!.getLatLng()
      emit('update:latlng', [p.lat, p.lng])
    })
  }

  if (!props.readonly) {
    map.on('click', (e: L.LeafletMouseEvent) => {
      const next: [number, number] = [e.latlng.lat, e.latlng.lng]
      marker?.setLatLng(next)
      emit('update:latlng', next)
    })
  }
}

// Keep the marker in sync when the parent changes the location out-of-band
// (e.g. an existing item loads, or AI fills the address) and recenter onto it.
// A click on THIS map already moved the marker to `next` in the click handler,
// so we compare against the marker's current position (not the map center):
// click-originated updates are then true no-ops and don't jerk the viewport,
// while genuine external changes still pan the map onto the new point.
watch(
  () => props.latlng,
  (next) => {
    if (!map || !marker || !next) return
    const prev = marker.getLatLng()
    const moved = Math.abs(prev.lat - next[0]) > 1e-6 || Math.abs(prev.lng - next[1]) > 1e-6
    if (!moved) return
    marker.setLatLng(next)
    map.panTo(next)
  },
)

onMounted(init)
onBeforeUnmount(() => {
  if (map) {
    chrome.detach()
    map.remove()
    map = null
    marker = null
  }
})
</script>

<template>
  <div ref="mapEl" class="w-full h-full" />
</template>
