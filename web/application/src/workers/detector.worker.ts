// Runs the YOLO model on the device with ONNX Runtime Web (WebGPU, or WebAssembly as a fallback).
// The runtime (~25 MB of WebAssembly) is only downloaded the first time this worker is used.
import type { InferenceSession, Tensor } from 'onnxruntime-web'
import { letterboxLayout, PAD_VALUE, toChw, toDetections } from '../lib/yolo'
import { serve } from './protocol'

type Ort = typeof import('onnxruntime-web')

let ort: Ort | null = null
let session: InferenceSession | null = null
let provider = ''
let labels: string[] = []
let inputSize = 640
let loadedUrl = ''

const canvas = new OffscreenCanvas(1, 1)
const context = canvas.getContext('2d', { alpha: false, willReadFrequently: true })

async function createSession(model: ArrayBuffer): Promise<void> {
  ort ??= (await import('onnxruntime-web/webgpu')) as unknown as Ort
  // Multi-threaded WebAssembly needs a cross-origin isolated page (COOP/COEP headers).
  ort.env.wasm.numThreads = self.crossOriginIsolated ? Math.min(4, navigator.hardwareConcurrency) : 1

  const candidates = 'gpu' in navigator ? ['webgpu', 'wasm'] : ['wasm']
  for (const candidate of candidates) {
    try {
      session = await ort.InferenceSession.create(model, {
        executionProviders: [candidate],
        graphOptimizationLevel: 'all',
      })
      provider = candidate
      return
    } catch (error) {
      if (candidate === candidates.at(-1)) throw error
    }
  }
}

serve(async (request) => {
  switch (request.type) {
    case 'load': {
      labels = request.labels
      inputSize = request.inputSize
      if (session && loadedUrl === request.url) return provider
      const response = await fetch(request.url)
      if (!response.ok) throw new Error(`Could not download the model (${response.status}).`)
      await session?.release()
      session = null
      await createSession(await response.arrayBuffer())
      loadedUrl = request.url
      return provider
    }

    case 'detect': {
      if (!session || !ort || !context) throw new Error('On-device model not loaded.')
      const { bitmap, minScore } = request
      const started = performance.now()
      const layout = letterboxLayout(bitmap.width, bitmap.height, inputSize)

      canvas.width = layout.inputWidth
      canvas.height = layout.inputHeight
      context.fillStyle = `rgb(${PAD_VALUE} ${PAD_VALUE} ${PAD_VALUE})`
      context.fillRect(0, 0, layout.inputWidth, layout.inputHeight)
      context.drawImage(bitmap, layout.padX, layout.padY, layout.width, layout.height)
      const pixels = context.getImageData(0, 0, layout.inputWidth, layout.inputHeight).data

      const input = new ort.Tensor('float32', toChw(pixels, layout.inputWidth, layout.inputHeight), [
        1,
        3,
        layout.inputHeight,
        layout.inputWidth,
      ])
      const outputs = await session.run({ [session.inputNames[0]]: input })
      const output = outputs[session.outputNames[0]] as Tensor
      const data = (await output.getData()) as Float32Array
      input.dispose()
      output.dispose()

      return {
        width: bitmap.width,
        height: bitmap.height,
        inference_ms: Math.round((performance.now() - started) * 100) / 100,
        detections: toDetections(data, layout, labels, minScore),
      }
    }

    default:
      throw new Error(`Unsupported request: ${request.type}`)
  }
})
