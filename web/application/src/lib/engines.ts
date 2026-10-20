import { type DetectionResult, streamUrl } from './api'
import type { EngineKind } from './policy'
import { detectOnDevice, encodeFrame } from './vision'

/** Something that turns a frame into detections. */
export interface Engine {
  kind: EngineKind
  /** Frames that may be in flight at once. */
  maxInFlight: number
  /** Takes ownership of the bitmap. */
  detect(frame: ImageBitmap): Promise<DetectionResult>
}

const MAX_RETRY_MS = 10_000
const JPEG_QUALITY = 0.7

/**
 * Persistent WebSocket to the server, reconnecting with exponential backoff.
 *
 * Two frames may be in flight: while the server runs the model on one, the next is already on the
 * wire, hiding network latency. Results come back in order, so a FIFO matches them to requests.
 */
export class ServerEngine implements Engine {
  readonly kind = 'server'
  readonly maxInFlight = 2
  open = false

  private socket: WebSocket | null = null
  private pending: { resolve: (r: DetectionResult) => void; reject: (e: Error) => void }[] = []
  private attempt = 0
  private retryTimer: number | undefined
  private closed = false
  private readonly onChange: (open: boolean) => void

  constructor(onChange: (open: boolean) => void) {
    this.onChange = onChange
    this.connect()
  }

  private connect(): void {
    const socket = new WebSocket(streamUrl())
    this.socket = socket
    socket.onopen = () => {
      this.attempt = 0
      this.open = true
      this.onChange(true)
    }
    socket.onmessage = ({ data }: MessageEvent<string>) => {
      const call = this.pending.shift()
      const message = JSON.parse(data) as DetectionResult | { error: string }
      if (!call) return
      if ('error' in message) call.reject(new Error(message.error))
      else call.resolve(message)
    }
    socket.onclose = () => {
      this.open = false
      this.failPending(new Error('Connection to the server lost.'))
      if (this.closed) return
      this.onChange(false)
      this.retryTimer = window.setTimeout(
        () => this.connect(),
        Math.min(1000 * 2 ** this.attempt++, MAX_RETRY_MS),
      )
    }
  }

  private failPending(error: Error): void {
    this.pending.splice(0).forEach((call) => call.reject(error))
  }

  async detect(frame: ImageBitmap): Promise<DetectionResult> {
    const jpeg = await encodeFrame(frame, JPEG_QUALITY)
    const socket = this.socket
    if (!this.open || !socket) throw new Error('Server not connected.')
    return new Promise((resolve, reject) => {
      this.pending.push({ resolve, reject })
      socket.send(jpeg)
    })
  }

  close(): void {
    this.closed = true
    window.clearTimeout(this.retryTimer)
    this.socket?.close()
    this.failPending(new Error('Stream closed.'))
  }
}

export class DeviceEngine implements Engine {
  readonly kind = 'device'
  readonly maxInFlight = 1
  readonly provider: string

  constructor(provider: string) {
    this.provider = provider
  }

  detect(frame: ImageBitmap): Promise<DetectionResult> {
    return detectOnDevice(frame)
  }
}
