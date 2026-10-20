// JPEG-encodes camera frames off the main thread, so the UI stays smooth on low-end phones.
import { serve } from './protocol'

const canvas = new OffscreenCanvas(1, 1)
const context = canvas.getContext('2d', { alpha: false })

serve(async (request) => {
  if (request.type !== 'encode') throw new Error(`Unsupported request: ${request.type}`)
  if (!context) throw new Error('2D canvas unavailable.')
  const { bitmap, quality } = request
  if (canvas.width !== bitmap.width) canvas.width = bitmap.width
  if (canvas.height !== bitmap.height) canvas.height = bitmap.height
  context.drawImage(bitmap, 0, 0)
  return canvas.convertToBlob({ type: 'image/jpeg', quality })
})
