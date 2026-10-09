/**
 * Framing policy of the SPA (defence in depth behind nginx, which only lets
 * other sites frame /embed/viz/<uuid>): when the app runs inside a frame, the
 * viz embed is the ONLY page it renders. Any other route shows a bare "open
 * the platform" link instead (no chrome, no login form to overlay), and the
 * router refuses to navigate anywhere else while framed.
 */

/** Same pattern as nginx's $hp_embed_frame map (docker/frontend/nginx.conf). */
export const EMBED_PATH_RE = /^\/embed\/viz\/[0-9a-fA-F-]{36}\/?$/

/** The viz embed route's name (router/index.ts). */
export const EMBED_ROUTE_NAME = 'viz-embed'

type WindowLike = { self: unknown; top: unknown } | null | undefined

/** True inside an iframe. A cross-origin parent can throw on access: framed. */
export function isFramed(win: WindowLike = typeof window !== 'undefined' ? window : null): boolean {
  if (!win) return false
  try {
    return win.self !== win.top
  } catch {
    return true
  }
}

export function isEmbedPath(path: string | null | undefined): boolean {
  return !!path && EMBED_PATH_RE.test(path)
}
