// YOLO pre/post-processing for on-device inference. Mirrors server/application/imaging.py, so both
// engines see exactly the same input and produce the same boxes.
import type { Detection } from './api'

export const PAD_VALUE = 114
export const STRIDE = 32
/** Values per output row: x1, y1, x2, y2, score, class (the exported graph includes NMS). */
export const ROW_SIZE = 6

export interface Layout {
  /** Network input size (padded to a multiple of the stride: rectangular inference). */
  inputWidth: number
  inputHeight: number
  /** Where the resized image sits inside the input. */
  scale: number
  padX: number
  padY: number
  width: number
  height: number
  sourceWidth: number
  sourceHeight: number
}

export function letterboxLayout(sourceWidth: number, sourceHeight: number, size: number): Layout {
  const scale = Math.min(size / sourceWidth, size / sourceHeight)
  const width = Math.max(1, Math.round(sourceWidth * scale))
  const height = Math.max(1, Math.round(sourceHeight * scale))
  const inputWidth = Math.ceil(width / STRIDE) * STRIDE
  const inputHeight = Math.ceil(height / STRIDE) * STRIDE
  return {
    inputWidth,
    inputHeight,
    scale,
    padX: Math.floor((inputWidth - width) / 2),
    padY: Math.floor((inputHeight - height) / 2),
    width,
    height,
    sourceWidth,
    sourceHeight,
  }
}

/** RGBA pixels (HWC, 0-255) -> planar RGB float32 (CHW, 0-1), the network's input format. */
export function toChw(rgba: Uint8ClampedArray, width: number, height: number): Float32Array {
  const plane = width * height
  const out = new Float32Array(3 * plane)
  for (let i = 0, p = 0; p < plane; i += 4, p++) {
    out[p] = rgba[i] / 255
    out[p + plane] = rgba[i + 1] / 255
    out[p + 2 * plane] = rgba[i + 2] / 255
  }
  return out
}

const clamp01 = (value: number) => Math.min(1, Math.max(0, value))

/** Model output (input pixels) -> detections normalised to the source image. */
export function toDetections(
  output: ArrayLike<number>,
  layout: Layout,
  labels: string[],
  minScore: number,
): Detection[] {
  const { scale, padX, padY, sourceWidth, sourceHeight } = layout
  const detections: Detection[] = []
  for (let r = 0; r + ROW_SIZE <= output.length; r += ROW_SIZE) {
    const score = output[r + 4]
    if (score < minScore) continue
    const classId = Math.round(output[r + 5])
    detections.push({
      label: labels[classId] ?? `class ${classId}`,
      class_id: classId,
      confidence: Math.round(score * 1e4) / 1e4,
      box: {
        x1: clamp01((output[r] - padX) / scale / sourceWidth),
        y1: clamp01((output[r + 1] - padY) / scale / sourceHeight),
        x2: clamp01((output[r + 2] - padX) / scale / sourceWidth),
        y2: clamp01((output[r + 3] - padY) / scale / sourceHeight),
      },
    })
  }
  return detections
}
