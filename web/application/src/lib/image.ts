export interface Size {
  width: number
  height: number
}

/** Shrinks a size so its longest side is at most `maxSide` (never upscales). */
export function fitWithin({ width, height }: Size, maxSide: number): Size {
  const scale = Math.min(1, maxSide / Math.max(width, height))
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  }
}

/**
 * Resizes and encodes an image as JPEG. The model works at 640 px: sending anything bigger
 * only wastes bandwidth.
 */
export function encodeJpeg(
  source: CanvasImageSource,
  sourceSize: Size,
  { maxSide = 640, quality = 0.75, canvas = document.createElement('canvas') } = {},
): Promise<Blob> {
  const { width, height } = fitWithin(sourceSize, maxSide)
  if (canvas.width !== width) canvas.width = width
  if (canvas.height !== height) canvas.height = height

  const ctx = canvas.getContext('2d')
  if (!ctx) return Promise.reject(new Error('2D canvas unavailable.'))
  ctx.drawImage(source, 0, 0, width, height)

  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('Could not encode the image.'))),
      'image/jpeg',
      quality,
    ),
  )
}
