/**
 * 浏览器端战绩图压缩：等比缩放长边 ≤ 1280px 并转为 WebP（回落 JPEG），
 * 在保证 ID/KDA/胜负清晰的前提下将单张体积压至约 100~150KB。
 */

const MAX_LONG_SIDE = 1280
const WEBP_QUALITY = 0.78
const JPEG_QUALITY = 0.8

function encodeCanvas(
  canvas: HTMLCanvasElement,
  mime: string,
  quality: number,
): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, mime, quality))
}

export async function compressMatchImage(file: File): Promise<File> {
  if (typeof createImageBitmap !== 'function') return file
  let bitmap: ImageBitmap | null = null
  try {
    bitmap = await createImageBitmap(file)
    const { width, height } = bitmap
    const longSide = Math.max(width, height)
    const scale = longSide > MAX_LONG_SIDE ? MAX_LONG_SIDE / longSide : 1
    const targetW = Math.max(1, Math.round(width * scale))
    const targetH = Math.max(1, Math.round(height * scale))

    const canvas = document.createElement('canvas')
    canvas.width = targetW
    canvas.height = targetH
    const ctx = canvas.getContext('2d')
    if (!ctx) return file

    ctx.imageSmoothingEnabled = true
    ctx.imageSmoothingQuality = 'high'
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, targetW, targetH)
    ctx.drawImage(bitmap, 0, 0, targetW, targetH)

    let blob = await encodeCanvas(canvas, 'image/webp', WEBP_QUALITY)
    let outMime = 'image/webp'
    let ext = 'webp'

    // 极少数旧浏览器可能不支持 toBlob('image/webp')，回落为 JPEG
    if (!blob || blob.type !== 'image/webp') {
      blob = await encodeCanvas(canvas, 'image/jpeg', JPEG_QUALITY)
      outMime = 'image/jpeg'
      ext = 'jpg'
    }
    if (!blob) return file

    // 若原图已经比压缩产物更小且尺寸本身就在限制内，直接保留原图
    if (scale === 1 && blob.size >= file.size) {
      return file
    }

    const baseName = file.name.replace(/\.[^.]+$/, '') || 'match'
    return new File([blob], `${baseName}.${ext}`, { type: outMime })
  } catch {
    return file
  } finally {
    bitmap?.close()
  }
}
