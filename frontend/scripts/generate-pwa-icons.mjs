import fs from 'node:fs/promises'
import path from 'node:path'
import sharp from 'sharp'

const projectRoot = path.resolve(new URL('.', import.meta.url).pathname, '..')
const publicDir = path.join(projectRoot, 'public')
const srcIcon = path.join(publicDir, 'vite.svg')
const iconsDir = path.join(publicDir, 'icons')

await fs.mkdir(iconsDir, { recursive: true })

const targets = [
  { size: 192, file: 'icon-192.png' },
  { size: 512, file: 'icon-512.png' },
]

// Maskable variants: launchers crop to a circle/squircle, so the artwork must
// sit inside the central 80% "safe zone" on a full-bleed brand background.
const maskableTargets = [
  { size: 192, file: 'icon-maskable-192.png' },
  { size: 512, file: 'icon-maskable-512.png' },
]
const MASKABLE_BG = { r: 199, g: 107, b: 74, alpha: 1 } // theme_color #c76b4a

for (const { size, file } of targets) {
  const outPath = path.join(iconsDir, file)
  await sharp(srcIcon)
    .resize(size, size, { fit: 'contain', background: { r: 250, g: 250, b: 249, alpha: 1 } })
    .png()
    .toFile(outPath)
  // eslint-disable-next-line no-console
  console.log(`Generated ${outPath}`)
}

for (const { size, file } of maskableTargets) {
  const outPath = path.join(iconsDir, file)
  const inner = Math.round(size * 0.6)
  const art = await sharp(srcIcon)
    .resize(inner, inner, { fit: 'contain', background: { r: 0, g: 0, b: 0, alpha: 0 } })
    .png()
    .toBuffer()
  await sharp({ create: { width: size, height: size, channels: 4, background: MASKABLE_BG } })
    .composite([{ input: art, gravity: 'center' }])
    .png()
    .toFile(outPath)
  // eslint-disable-next-line no-console
  console.log(`Generated ${outPath}`)
}
