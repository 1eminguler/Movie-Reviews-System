import { API_URL } from '../config.ts'

export const ALLOWED_AVATAR_TYPES = ['image/jpeg', 'image/png', 'image/webp'] as const
export const MAX_AVATAR_INPUT_BYTES = 10 * 1024 * 1024 // 10 MB
export const MAX_AVATAR_OUTPUT_BYTES = 120 * 1024 // 120 KB
export const AVATAR_SIZE = 256

// Göreli avatar yolunu API adresiyle birleştirir; data: ve http(s): adreslerini olduğu gibi bırakır
export function avatarSrc(url: string | null | undefined): string | null {
  if (!url) return null
  if (url.startsWith('/')) return `${API_URL}${url}`
  return url
}

// Avatar yoksa gösterilecek 1-2 harflik baş harfler
export function getUserInitials(name: string | null | undefined): string {
  const cleaned = (name ?? '').trim()
  if (!cleaned) return '?'
  const parts = cleaned.split(/\s+/).filter(Boolean)
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase()
  }
  return `${parts[0][0] ?? ''}${parts[1][0] ?? ''}`.toUpperCase()
}

export function validateAvatarFile(file: File): string | null {
  if (!ALLOWED_AVATAR_TYPES.includes(file.type as (typeof ALLOWED_AVATAR_TYPES)[number])) {
    return 'Please select a JPEG, PNG, or WebP image.'
  }
  if (file.size > MAX_AVATAR_INPUT_BYTES) {
    return 'Image must be 10 MB or smaller.'
  }
  return null
}

async function decodeImage(
  file: File,
): Promise<{ width: number; height: number; draw: (ctx: CanvasRenderingContext2D, sx: number, sy: number, sw: number, sh: number, dw: number, dh: number) => void; cleanup: () => void }> {
  if (typeof createImageBitmap === 'function') {
    try {
      const bitmap = await createImageBitmap(file)
      return {
        width: bitmap.width,
        height: bitmap.height,
        draw: (ctx, sx, sy, sw, sh, dw, dh) => ctx.drawImage(bitmap, sx, sy, sw, sh, 0, 0, dw, dh),
        cleanup: () => bitmap.close(),
      }
    } catch {
      // Tarayıcı desteği eksikse HTMLImageElement yoluna düşülür
    }
  }

  const objectUrl = URL.createObjectURL(file)
  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const el = new Image()
    el.onload = () => resolve(el)
    el.onerror = () => reject(new Error('Could not decode image'))
    el.src = objectUrl
  })
  return {
    width: img.naturalWidth,
    height: img.naturalHeight,
    draw: (ctx, sx, sy, sw, sh, dw, dh) => ctx.drawImage(img, sx, sy, sw, sh, 0, 0, dw, dh),
    cleanup: () => URL.revokeObjectURL(objectUrl),
  }
}

function canvasToBlob(canvas: HTMLCanvasElement, mime: string, quality: number): Promise<Blob | null> {
  return new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(blob), mime, quality)
  })
}

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result)
      else reject(new Error('Failed to read image preview'))
    }
    reader.onerror = () => reject(reader.error ?? new Error('Failed to read image preview'))
    reader.readAsDataURL(blob)
  })
}

// Seçilen görseli ortadan kare kırpıp 256x256 boyutuna küçültür ve 120 KB altına sıkıştırır
export async function prepareAvatarImage(
  file: File,
): Promise<{ blob: Blob; filename: string; previewUrl: string }> {
  const decoded = await decodeImage(file)
  try {
    const canvas = document.createElement('canvas')
    canvas.width = AVATAR_SIZE
    canvas.height = AVATAR_SIZE
    const ctx = canvas.getContext('2d')
    if (!ctx) {
      throw new Error('Canvas 2D context is unavailable')
    }

    const side = Math.min(decoded.width, decoded.height)
    const sx = Math.max(0, Math.floor((decoded.width - side) / 2))
    const sy = Math.max(0, Math.floor((decoded.height - side) / 2))
    decoded.draw(ctx, sx, sy, side, side, AVATAR_SIZE, AVATAR_SIZE)

    const qualities = [0.88, 0.78, 0.68, 0.56, 0.44, 0.34]
    let chosen: Blob | null = null
    let filename = 'avatar.webp'

    for (const q of qualities) {
      const webp = await canvasToBlob(canvas, 'image/webp', q)
      if (!webp || webp.type !== 'image/webp') {
        chosen = null
        break
      }
      chosen = webp
      if (webp.size <= MAX_AVATAR_OUTPUT_BYTES) break
    }

    if (!chosen) {
      filename = 'avatar.jpg'
      for (const q of qualities) {
        const jpeg = await canvasToBlob(canvas, 'image/jpeg', q)
        if (jpeg) {
          chosen = jpeg
          if (jpeg.size <= MAX_AVATAR_OUTPUT_BYTES) break
        }
      }
    }

    if (!chosen) {
      throw new Error('Could not encode profile photo')
    }

    const previewUrl = await blobToDataUrl(chosen)
    return { blob: chosen, filename, previewUrl }
  } finally {
    decoded.cleanup()
  }
}
