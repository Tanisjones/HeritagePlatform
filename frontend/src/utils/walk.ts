/**
 * Walk mode ("Modo paseo") — pure helpers: distance/direction/time to the
 * next stop, the arrival rule and battery-aware geolocation options.
 * Coordinates are GeoJSON `[lng, lat]` (utils/geo.ts).
 */
import { haversineMeters, parsePoint, type LngLat } from '@/utils/geo'
import type { RouteStop } from '@/types/heritage'

/** Auto-arrival radius around the next stop. */
export const ARRIVAL_RADIUS_M = 30
/** A fix less precise than this never triggers an auto-arrival (jitter). */
export const MAX_FIX_ACCURACY_M = 50
/** Leisurely urban walking pace with stops at crossings (~4.5 km/h). */
export const WALK_METERS_PER_MINUTE = 75

export type CompassPoint = 'n' | 'ne' | 'e' | 'se' | 's' | 'sw' | 'w' | 'nw'

export function stopLngLat(stop: RouteStop | null | undefined): LngLat | null {
  // The routes API sends EWKT ("SRID=4326;POINT (lng lat)"); GeoJSON is
  // accepted too. parsePoint handles both and returns [lat, lng].
  const point = parsePoint(stop?.heritage_item?.location as Parameters<typeof parsePoint>[0])
  return point ? [point[1], point[0]] : null
}

export function distanceMeters(from: LngLat | null, to: LngLat | null): number | null {
  if (!from || !to) return null
  return haversineMeters(from, to)
}

/** Initial great-circle bearing from → to, degrees clockwise from north (0–360). */
export function bearingDegrees(from: LngLat, to: LngLat): number {
  const toRad = (d: number) => (d * Math.PI) / 180
  const [lng1, lat1] = from
  const [lng2, lat2] = to
  const phi1 = toRad(lat1)
  const phi2 = toRad(lat2)
  const dLambda = toRad(lng2 - lng1)
  const y = Math.sin(dLambda) * Math.cos(phi2)
  const x = Math.cos(phi1) * Math.sin(phi2) - Math.sin(phi1) * Math.cos(phi2) * Math.cos(dLambda)
  const deg = (Math.atan2(y, x) * 180) / Math.PI
  return (deg + 360) % 360
}

export function compassPoint(deg: number): CompassPoint {
  const points: CompassPoint[] = ['n', 'ne', 'e', 'se', 's', 'sw', 'w', 'nw']
  return points[Math.round((((deg % 360) + 360) % 360) / 45) % 8]!
}

/** Minutes on foot (at least 1 while there is any distance left). */
export function walkingMinutes(meters: number | null): number | null {
  if (meters === null || !Number.isFinite(meters)) return null
  if (meters <= 0) return 0
  return Math.max(1, Math.round(meters / WALK_METERS_PER_MINUTE))
}

/** Rounded for reading at a glance: 10 m steps, then km with one decimal. */
export function roundDistance(meters: number): { value: number; unit: 'm' | 'km' } {
  if (meters < 1000) return { value: Math.max(0, Math.round(meters / 10) * 10), unit: 'm' }
  return { value: Math.round(meters / 100) / 10, unit: 'km' }
}

/**
 * The arrival rule: within the radius on a usable fix. An unknown accuracy
 * counts as usable (some browsers don't report it).
 */
export function isArrival(
  distance: number | null,
  accuracy: number | null,
  radius = ARRIVAL_RADIUS_M,
  maxAccuracy = MAX_FIX_ACCURACY_M,
): boolean {
  if (distance === null || !Number.isFinite(distance)) return false
  if (accuracy !== null && accuracy > maxAccuracy) return false
  return distance <= radius
}

export function orderedStops(stops: RouteStop[] | null | undefined): RouteStop[] {
  return (stops ?? []).slice().sort((a, b) => a.order - b.order)
}

/** First stop (by order) not yet arrived at or skipped. */
export function nextPendingStop(stops: RouteStop[], done: Record<string, unknown>): RouteStop | null {
  return stops.find((s) => !done[s.id]) ?? null
}

export interface BatteryInfo {
  level: number
  charging: boolean
}

/**
 * Geolocation options for a walk: precise and fresh normally; on a low,
 * discharging battery, network-grade positions and cached fixes are good
 * enough at walking speed and cost far less.
 */
export function walkGeolocationOptions(battery: BatteryInfo | null): PositionOptions {
  const low = !!battery && !battery.charging && battery.level <= 0.2
  return low
    ? { enableHighAccuracy: false, maximumAge: 20_000, timeout: 30_000 }
    : { enableHighAccuracy: true, maximumAge: 5_000, timeout: 20_000 }
}

export function isLowBattery(battery: BatteryInfo | null): boolean {
  return !!battery && !battery.charging && battery.level <= 0.2
}
