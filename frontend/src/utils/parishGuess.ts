import { haversineMeters, parsePoint, type LngLat } from './geo';

/**
 * Best-effort parish for a point (Fase 1, "¿Dónde?" step).
 *
 * The parishes endpoint has no point query, and the seeded parishes carry no
 * boundary polygons, so two strategies are tried in order:
 *   1. boundary: if a parish exposes a GeoJSON (Multi)Polygon `boundary`
 *      that contains the point, that's the answer;
 *   2. nearest item: the parish of the closest existing heritage item within
 *      a radius (from GET /heritage-items/nearby/), which is how the city's
 *      own content already labels the area.
 * The result is a PRE-selection the contributor can always change.
 */

type Ring = number[][];
type PolygonCoords = Ring[];

interface GeoJsonPolygonish {
  type?: string;
  coordinates?: unknown;
}

export interface ParishLike {
  id: number;
  boundary?: unknown;
}

export interface NearbyItemLike {
  /** The list endpoints serve EWKT ("SRID=4326;POINT (lng lat)"); GeoJSON accepted too. */
  location?: string | { type?: string; coordinates?: unknown } | null;
  parish?: { id?: number } | number | null;
}

export type ParishGuess = { parishId: number; method: 'boundary' | 'nearest_item'; distanceM?: number };

/** Ray-casting point-in-ring (GeoJSON [lng, lat] ring). */
export function pointInRing([x, y]: LngLat, ring: Ring): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i] as [number, number];
    const [xj, yj] = ring[j] as [number, number];
    const intersects = yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi || Number.EPSILON) + xi;
    if (intersects) inside = !inside;
  }
  return inside;
}

function pointInPolygon(point: LngLat, polygon: PolygonCoords): boolean {
  if (!polygon.length || !pointInRing(point, polygon[0]!)) return false;
  // Holes.
  return !polygon.slice(1).some((hole) => pointInRing(point, hole));
}

/** True when a GeoJSON Polygon/MultiPolygon (object or JSON string) contains the point. */
export function boundaryContains(boundary: unknown, point: LngLat): boolean {
  let geom = boundary as GeoJsonPolygonish | null;
  if (typeof boundary === 'string') {
    try {
      geom = JSON.parse(boundary);
    } catch {
      return false;
    }
  }
  if (!geom || typeof geom !== 'object' || !Array.isArray(geom.coordinates)) return false;
  if (geom.type === 'Polygon') return pointInPolygon(point, geom.coordinates as PolygonCoords);
  if (geom.type === 'MultiPolygon') {
    return (geom.coordinates as PolygonCoords[]).some((poly) => pointInPolygon(point, poly));
  }
  return false;
}

function itemPoint(item: NearbyItemLike): LngLat | null {
  const latLng = parsePoint(item.location ?? null);
  return latLng ? [latLng[1], latLng[0]] : null;
}

function itemParishId(item: NearbyItemLike): number | null {
  const p = item.parish;
  if (typeof p === 'number') return p;
  return typeof p?.id === 'number' ? p.id : null;
}

export function guessParish(
  point: LngLat,
  parishes: ParishLike[],
  nearbyItems: NearbyItemLike[] = [],
  maxDistanceM = 2000,
): ParishGuess | null {
  for (const parish of parishes) {
    if (parish.boundary && boundaryContains(parish.boundary, point)) {
      return { parishId: parish.id, method: 'boundary' };
    }
  }
  const known = new Set(parishes.map((p) => p.id));
  let best: ParishGuess | null = null;
  for (const item of nearbyItems) {
    const where = itemPoint(item);
    const parishId = itemParishId(item);
    if (!where || parishId === null || !known.has(parishId)) continue;
    const d = haversineMeters(point, where);
    if (d <= maxDistanceM && (!best || d < (best.distanceM ?? Infinity))) {
      best = { parishId, method: 'nearest_item', distanceM: d };
    }
  }
  return best;
}
