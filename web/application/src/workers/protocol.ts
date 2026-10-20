// Messages exchanged with the vision workers (request/response correlated by `id`).
import type { DetectionResult } from '../lib/api'

export type Request =
  | { type: 'encode'; bitmap: ImageBitmap; quality: number }
  | { type: 'load'; url: string; labels: string[]; inputSize: number }
  | { type: 'detect'; bitmap: ImageBitmap; minScore: number }

export interface ResultOf {
  encode: Blob
  /** Execution provider actually used ("webgpu" or "wasm"). */
  load: string
  detect: DetectionResult
}

export type Envelope = Request & { id: number }

export type Reply = { id: number; ok: true; result: unknown } | { id: number; ok: false; error: string }

/** Minimal typing of a dedicated worker's global scope (the DOM and WebWorker libs conflict). */
export interface WorkerScope {
  onmessage: ((event: MessageEvent<Envelope>) => void) | null
  postMessage(message: Reply, transfer?: Transferable[]): void
}

export function serve(handle: (request: Request) => Promise<unknown>): void {
  const scope = self as unknown as WorkerScope
  scope.onmessage = async ({ data }) => {
    try {
      scope.postMessage({ id: data.id, ok: true, result: await handle(data) })
    } catch (error) {
      scope.postMessage({
        id: data.id,
        ok: false,
        error: error instanceof Error ? error.message : String(error),
      })
    } finally {
      if ('bitmap' in data) data.bitmap.close()
    }
  }
}
