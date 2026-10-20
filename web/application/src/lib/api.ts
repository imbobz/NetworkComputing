// Server API contract (see server/application/schemas.py).

export interface Box {
  x1: number
  y1: number
  x2: number
  y2: number
}

export interface Detection {
  label: string
  class_id: number
  confidence: number
  /** Coordinates normalised between 0 and 1. */
  box: Box
}

export interface DetectionResult {
  width: number
  height: number
  inference_ms: number
  detections: Detection[]
}

export interface ModelInfo {
  name: string
  device: string
  labels: string[]
  input_size: number
  /** Content hash of the model file: changes whenever the model changes. */
  version: string
  size_bytes: number
  /** ONNX file, to run the same model in the browser. */
  url: string
}

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null
    const detail = typeof body?.detail === 'string' ? body.detail : null
    throw new ApiError(detail ?? `Server error (${response.status})`, response.status)
  }
  return (await response.json()) as T
}

/** True when the server could not be reached at all (as opposed to rejecting the request). */
export function isUnreachable(error: unknown): boolean {
  return error instanceof TypeError || (error instanceof ApiError && error.status >= 502)
}

export function fetchModelInfo(signal?: AbortSignal): Promise<ModelInfo> {
  return request('/api/model', { signal })
}

export function detectImage(image: Blob, signal?: AbortSignal): Promise<DetectionResult> {
  const form = new FormData()
  form.append('image', image, 'image.jpg')
  return request('/api/detect', { method: 'POST', body: form, signal })
}

/** WebSocket stream URL, on the same origin as the page (http → ws, https → wss). */
export function streamUrl(location: Pick<Location, 'protocol' | 'host'> = window.location): string {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${location.host}/api/ws`
}
