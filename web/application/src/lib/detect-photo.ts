import { type DetectionResult, detectImage, isUnreachable, type ModelInfo } from './api'
import type { EngineMode } from './policy'
import { detectOnDevice, loadDeviceModel } from './vision'

async function onDevice(image: Blob, model: ModelInfo | null): Promise<DetectionResult> {
  if (!model) throw new Error('Model information unavailable: connect to the server once first.')
  await loadDeviceModel(model)
  return detectOnDevice(await createImageBitmap(image))
}

/** Detects objects in a still image with the chosen engine (auto: server, device if offline). */
export async function detectPhoto(
  image: Blob,
  mode: EngineMode,
  model: ModelInfo | null,
  signal?: AbortSignal,
): Promise<DetectionResult> {
  if (mode === 'device') return onDevice(image, model)
  try {
    return await detectImage(image, signal)
  } catch (error) {
    if (mode === 'auto' && !signal?.aborted && isUnreachable(error)) return onDevice(image, model)
    throw error
  }
}
