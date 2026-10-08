/**
 * Client-side image downscale for phone uploads (Fase 1).
 *
 * A modern phone photo is 4000×3000 px and 3–8 MB; the platform never shows
 * more than ~2000 px, so re-encoding on the device before upload saves most of
 * the mobile data and makes the upload (and an offline replay) much faster.
 *
 * Privacy side effect, on purpose: the output is a fresh canvas encode, so it
 * carries NO EXIF metadata — the camera's GPS coordinates, device model and
 * timestamp are stripped before the file ever leaves the phone. Orientation is
 * applied while decoding (`imageOrientation: 'from-image'`), so stripping the
 * EXIF orientation tag doesn't leave photos sideways.
 *
 * BEST EFFORT ONLY: when the browser can't decode the photo (HEIC on Chrome /
 * Firefox, a corrupt file) the ORIGINAL is uploaded, EXIF included. The
 * backend strips EXIF/GPS from every uploaded image, and that is what the UI
 * copy promises — never claim the client step happened for sure.
 *
 * Everything browser-specific (decode + canvas) is injectable so the sizing and
 * fallback logic is unit-testable without a real canvas.
 */

export const DEFAULT_MAX_DIMENSION = 2000;
export const DEFAULT_JPEG_QUALITY = 0.85;

export interface TargetSize {
  width: number;
  height: number;
  /** True when the image had to shrink. */
  scaled: boolean;
}

/** Fit (width, height) inside a maxDim×maxDim box, keeping the aspect ratio. */
export function computeTargetSize(width: number, height: number, maxDim = DEFAULT_MAX_DIMENSION): TargetSize {
  if (!(width > 0) || !(height > 0)) return { width: 0, height: 0, scaled: false };
  const longest = Math.max(width, height);
  if (longest <= maxDim) return { width: Math.round(width), height: Math.round(height), scaled: false };
  const ratio = maxDim / longest;
  return {
    width: Math.max(1, Math.round(width * ratio)),
    height: Math.max(1, Math.round(height * ratio)),
    scaled: true,
  };
}

/**
 * Formats we leave untouched: GIFs (re-encoding would drop the animation) and
 * SVG (vector — nothing to downscale, and a canvas would rasterise it).
 */
export function isPassthroughImage(mimeType: string): boolean {
  const type = (mimeType || '').toLowerCase();
  // An EMPTY type is not a pass-through: some Android pickers report HEIC/JPEG
  // photos with no MIME — attempt the decode (and EXIF strip) anyway; a
  // non-decodable file simply falls back to the original below.
  if (!type) return false;
  return type === 'image/gif' || type === 'image/svg+xml' || !type.startsWith('image/');
}

const IMAGE_EXTENSION = /\.(jpe?g|png|webp|heic|heif|avif|bmp|tiff?)$/i;

/** A picked file worth treating as a photo: an image MIME, or no MIME but an image extension. */
export function isLikelyImageFile(file: { type?: string; name?: string }): boolean {
  const type = (file.type || '').toLowerCase();
  if (type) return type.startsWith('image/');
  return IMAGE_EXTENSION.test(file.name || '');
}

/** `IMG_1234.HEIC` → `IMG_1234.jpg` */
export function jpegFileName(name: string): string {
  const base = (name || 'foto').replace(/\.[^./\\]+$/, '') || 'foto';
  return `${base}.jpg`;
}

export interface DecodedImage {
  width: number;
  height: number;
  source: CanvasImageSource;
  close?: () => void;
}

export interface CanvasLike {
  width: number;
  height: number;
  getContext(type: '2d'): {
    fillStyle: string | CanvasGradient | CanvasPattern;
    fillRect(x: number, y: number, w: number, h: number): void;
    drawImage(image: CanvasImageSource, dx: number, dy: number, dw: number, dh: number): void;
  } | null;
  toBlob(callback: (blob: Blob | null) => void, type?: string, quality?: number): void;
}

export interface DownscaleEnv {
  decode: (file: Blob) => Promise<DecodedImage>;
  createCanvas: (width: number, height: number) => CanvasLike;
}

export interface DownscaleOptions {
  maxDimension?: number;
  quality?: number;
}

async function browserDecode(file: Blob): Promise<DecodedImage> {
  if (typeof createImageBitmap === 'function') {
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    return { width: bitmap.width, height: bitmap.height, source: bitmap, close: () => bitmap.close() };
  }
  // Fallback for engines without createImageBitmap: an <img> (browsers apply
  // EXIF orientation to <img> by default since 2020).
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.decoding = 'async';
    img.src = url;
    await img.decode();
    return { width: img.naturalWidth, height: img.naturalHeight, source: img };
  } finally {
    URL.revokeObjectURL(url);
  }
}

function browserCanvas(width: number, height: number): CanvasLike {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas as unknown as CanvasLike;
}

export const browserDownscaleEnv: DownscaleEnv = { decode: browserDecode, createCanvas: browserCanvas };

/**
 * Re-encode an image as a ≤maxDimension JPEG with no EXIF. Always re-encodes
 * (not only when oversized) so the EXIF/GPS strip is consistent. Never throws:
 * any decode/encode failure (e.g. HEIC on a browser that can't decode it)
 * returns the original file so the contribution can still go through.
 */
export async function downscaleImage(
  file: File,
  options: DownscaleOptions = {},
  env: DownscaleEnv = browserDownscaleEnv,
): Promise<File> {
  if (isPassthroughImage(file.type)) return file;
  const maxDim = options.maxDimension ?? DEFAULT_MAX_DIMENSION;
  const quality = options.quality ?? DEFAULT_JPEG_QUALITY;

  let decoded: DecodedImage | null = null;
  try {
    decoded = await env.decode(file);
    const target = computeTargetSize(decoded.width, decoded.height, maxDim);
    if (!target.width || !target.height) return file;

    const canvas = env.createCanvas(target.width, target.height);
    canvas.width = target.width;
    canvas.height = target.height;
    const ctx = canvas.getContext('2d');
    if (!ctx) return file;
    // JPEG has no alpha: paint white first so transparent PNG areas don't turn black.
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, target.width, target.height);
    ctx.drawImage(decoded.source, 0, 0, target.width, target.height);

    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));
    if (!blob || !blob.size) return file;
    return new File([blob], jpegFileName(file.name), { type: 'image/jpeg', lastModified: Date.now() });
  } catch {
    return file;
  } finally {
    decoded?.close?.();
  }
}
