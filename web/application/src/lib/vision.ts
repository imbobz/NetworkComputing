// Main-thread side of the vision workers: promise-based calls, created lazily.
import type { Envelope, Reply, Request, ResultOf } from '../workers/protocol'
import type { DetectionResult, ModelInfo } from './api'

class WorkerClient {
  private readonly worker: Worker
  private readonly pending = new Map<number, { resolve: (v: unknown) => void; reject: (e: Error) => void }>()
  private nextId = 1

  constructor(worker: Worker) {
    this.worker = worker
    worker.onmessage = ({ data }: MessageEvent<Reply>) => {
      const call = this.pending.get(data.id)
      if (!call) return
      this.pending.delete(data.id)
      if (data.ok) call.resolve(data.result)
      else call.reject(new Error(data.error))
    }
    worker.onerror = (event) => {
      const error = new Error(event.message || 'Worker crashed.')
      this.pending.forEach((call) => call.reject(error))
      this.pending.clear()
    }
  }

  call<T extends Request>(request: T, transfer: Transferable[] = []): Promise<ResultOf[T['type']]> {
    const id = this.nextId++
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve: resolve as (v: unknown) => void, reject })
      this.worker.postMessage({ ...request, id } satisfies Envelope, transfer)
    })
  }
}

let encoder: WorkerClient | null = null
let detector: WorkerClient | null = null
let loading: { url: string; promise: Promise<string> } | null = null

/** JPEG-encodes a frame in a worker. Takes ownership of the bitmap. */
export function encodeFrame(bitmap: ImageBitmap, quality = 0.7): Promise<Blob> {
  encoder ??= new WorkerClient(
    new Worker(new URL('../workers/encoder.worker.ts', import.meta.url), { type: 'module' }),
  )
  return encoder.call({ type: 'encode', bitmap, quality }, [bitmap])
}

function detectorWorker(): WorkerClient {
  detector ??= new WorkerClient(
    new Worker(new URL('../workers/detector.worker.ts', import.meta.url), { type: 'module' }),
  )
  return detector
}

/** Downloads (once per model version) and initialises the on-device model. Resolves to the provider. */
export function loadDeviceModel(model: ModelInfo): Promise<string> {
  if (loading?.url !== model.url) {
    const promise = detectorWorker().call({
      type: 'load',
      url: model.url,
      labels: model.labels,
      inputSize: model.input_size,
    })
    loading = { url: model.url, promise }
    promise.catch(() => {
      if (loading?.promise === promise) loading = null // allow a retry
    })
  }
  return loading.promise
}

/** Runs the on-device model. Takes ownership of the bitmap. */
export function detectOnDevice(bitmap: ImageBitmap, minScore = 0.25): Promise<DetectionResult> {
  return detectorWorker().call({ type: 'detect', bitmap, minScore }, [bitmap])
}
