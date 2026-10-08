import es from '@/i18n/locales/es.json'
import en from '@/i18n/locales/en.json'
import { describe, it, expect, vi } from 'vitest'
import {
  computeTargetSize,
  downscaleImage,
  isLikelyImageFile,
  isPassthroughImage,
  jpegFileName,
  type CanvasLike,
  type DownscaleEnv,
} from '@/utils/imageDownscale'

describe('computeTargetSize', () => {
  it('leaves images within the box alone', () => {
    expect(computeTargetSize(1600, 1200, 2000)).toEqual({ width: 1600, height: 1200, scaled: false })
    expect(computeTargetSize(2000, 2000, 2000)).toEqual({ width: 2000, height: 2000, scaled: false })
  })

  it('fits the longest side to maxDim keeping the aspect ratio (landscape and portrait)', () => {
    expect(computeTargetSize(4000, 3000, 2000)).toEqual({ width: 2000, height: 1500, scaled: true })
    expect(computeTargetSize(3024, 4032, 2000)).toEqual({ width: 1500, height: 2000, scaled: true })
  })

  it('never collapses a very thin image to zero', () => {
    expect(computeTargetSize(10000, 1, 2000)).toEqual({ width: 2000, height: 1, scaled: true })
  })

  it('rejects nonsense dimensions', () => {
    expect(computeTargetSize(0, 100)).toEqual({ width: 0, height: 0, scaled: false })
    expect(computeTargetSize(NaN, 100).width).toBe(0)
  })
})

describe('helpers', () => {
  it('passes GIF / SVG / non-images through untouched', () => {
    expect(isPassthroughImage('image/gif')).toBe(true)
    expect(isPassthroughImage('image/svg+xml')).toBe(true)
    expect(isPassthroughImage('video/mp4')).toBe(true)
    expect(isPassthroughImage('image/jpeg')).toBe(false)
    expect(isPassthroughImage('image/heic')).toBe(false)
    // No MIME (some Android pickers): attempt the decode/EXIF strip anyway.
    expect(isPassthroughImage('')).toBe(false)
  })

  it('recognises photos with an empty MIME by their extension', () => {
    expect(isLikelyImageFile({ type: '', name: 'IMG_1.HEIC' })).toBe(true)
    expect(isLikelyImageFile({ type: '', name: 'nota.txt' })).toBe(false)
    expect(isLikelyImageFile({ type: 'image/jpeg', name: 'x' })).toBe(true)
    expect(isLikelyImageFile({ type: 'video/mp4', name: 'x.jpg' })).toBe(false)
  })

  it('the UI copy never promises the client-side strip unconditionally (the server is the guarantee)', () => {
    for (const note of [es.contribution.quick.capture.privacyNote, es.research.capture.photosPrivacy]) {
      expect(note).toMatch(/servidor/)
      expect(note).toMatch(/^Si tu navegador puede/)
    }
    for (const note of [en.contribution.quick.capture.privacyNote, en.research.capture.photosPrivacy]) {
      expect(note).toMatch(/server/)
    }
  })

  it('renames the output to .jpg', () => {
    expect(jpegFileName('IMG_1234.HEIC')).toBe('IMG_1234.jpg')
    expect(jpegFileName('foto.png')).toBe('foto.jpg')
    expect(jpegFileName('sin-extension')).toBe('sin-extension.jpg')
    expect(jpegFileName('')).toBe('foto.jpg')
  })
})

/** A canvas double that records what was drawn and "encodes" to a small blob. */
function fakeEnv(width: number, height: number, opts: { encodeFails?: boolean; decodeFails?: boolean } = {}) {
  const calls = { canvas: [] as Array<[number, number]>, drawn: [] as number[][], toBlob: [] as Array<[string?, number?]>, fill: '' }
  const close = vi.fn()
  const env: DownscaleEnv = {
    decode: async () => {
      if (opts.decodeFails) throw new Error('cannot decode')
      return { width, height, source: {} as CanvasImageSource, close }
    },
    createCanvas: (w, h) => {
      calls.canvas.push([w, h])
      const canvas: CanvasLike = {
        width: w,
        height: h,
        getContext: () => ({
          fillStyle: '',
          fillRect() {
            calls.fill = String(this.fillStyle)
          },
          drawImage: (_img, x, y, dw, dh) => calls.drawn.push([x, y, dw, dh]),
        }),
        toBlob: (cb, type, quality) => {
          calls.toBlob.push([type, quality])
          cb(opts.encodeFails ? null : new Blob(['jpeg-bytes'], { type: 'image/jpeg' }))
        },
      }
      return canvas
    },
  }
  return { env, calls, close }
}

const photo = (name = 'IMG_0001.jpg', type = 'image/jpeg') =>
  new File([new Uint8Array(5_000_000)], name, { type })

describe('downscaleImage', () => {
  it('re-encodes a big photo as a ≤2000 px JPEG at quality 0.85', async () => {
    const { env, calls, close } = fakeEnv(4032, 3024)
    const out = await downscaleImage(photo(), {}, env)

    expect(calls.canvas).toEqual([[2000, 1500]])
    expect(calls.drawn).toEqual([[0, 0, 2000, 1500]])
    expect(calls.toBlob).toEqual([['image/jpeg', 0.85]])
    // Transparent PNG areas would otherwise turn black in a JPEG.
    expect(calls.fill).toBe('#ffffff')
    expect(out.type).toBe('image/jpeg')
    expect(out.name).toBe('IMG_0001.jpg')
    expect(out.size).toBeLessThan(5_000_000)
    expect(close).toHaveBeenCalled() // ImageBitmap released
  })

  it('still re-encodes small images (strips EXIF consistently) without upscaling', async () => {
    const { env, calls } = fakeEnv(800, 600)
    const out = await downscaleImage(photo('small.png', 'image/png'), {}, env)
    expect(calls.canvas).toEqual([[800, 600]])
    expect(out.name).toBe('small.jpg')
  })

  it('honours custom limits', async () => {
    const { env, calls } = fakeEnv(3000, 3000)
    await downscaleImage(photo(), { maxDimension: 1000, quality: 0.7 }, env)
    expect(calls.canvas).toEqual([[1000, 1000]])
    expect(calls.toBlob).toEqual([['image/jpeg', 0.7]])
  })

  it('falls back to the original when decoding fails (e.g. HEIC on a browser without support)', async () => {
    const { env } = fakeEnv(4000, 3000, { decodeFails: true })
    const original = photo('IMG.HEIC', 'image/heic')
    expect(await downscaleImage(original, {}, env)).toBe(original)
  })

  it('falls back to the original when encoding fails', async () => {
    const { env } = fakeEnv(4000, 3000, { encodeFails: true })
    const original = photo()
    expect(await downscaleImage(original, {}, env)).toBe(original)
  })

  it('never touches GIFs (animation would be lost)', async () => {
    const { env, calls } = fakeEnv(4000, 3000)
    const gif = photo('anim.gif', 'image/gif')
    expect(await downscaleImage(gif, {}, env)).toBe(gif)
    expect(calls.canvas).toEqual([])
  })
})
