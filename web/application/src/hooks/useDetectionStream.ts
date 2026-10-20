import { type RefObject, useEffect, useState } from 'react'
import type { ModelInfo } from '../lib/api'
import { DeviceEngine, type Engine, ServerEngine } from '../lib/engines'
import { fitWithin } from '../lib/image'
import { chooseEngine, Ema, type EngineKind, type EngineMode } from '../lib/policy'
import { type Track, Tracker } from '../lib/tracker'
import { loadDeviceModel } from '../lib/vision'

export interface StreamState {
  tracks: Track[]
  /** Size of the analysed frames (boxes are normalised; only the ratio matters). */
  frame: { width: number; height: number } | null
  /** Engine that produced the last result. */
  engine: EngineKind | null
  /** "webgpu" or "wasm" once the on-device model is ready. */
  deviceProvider: string | null
  deviceLoading: boolean
  serverOnline: boolean
  stats: { fps: number; latencyMs: number; inferenceMs: number } | null
  error: string | null
}

const IDLE: StreamState = {
  tracks: [],
  frame: null,
  engine: null,
  deviceProvider: null,
  deviceLoading: false,
  serverOnline: false,
  stats: null,
  error: null,
}

/** The model works at 640 px: frames are downscaled before leaving the GPU. */
const FRAME_MAX_SIDE = 640
/** In auto mode, how often the idle engine gets one frame to keep its latency up to date. */
const PROBE_INTERVAL_MS = 3000

/**
 * Real-time detection on a <video>, on the server, on the device, or automatically on whichever is
 * faster. One frame is captured per *new* camera frame (requestVideoFrameCallback), each engine
 * keeps at most `maxInFlight` frames in flight, and results go through a tracker for stable boxes.
 */
export function useDetectionStream(
  videoRef: RefObject<HTMLVideoElement | null>,
  { enabled, mode, model }: { enabled: boolean; mode: EngineMode; model: ModelInfo | null },
): StreamState {
  const [state, setState] = useState<StreamState>(IDLE)
  const modelVersion = model?.version

  useEffect(() => {
    const video = videoRef.current
    if (!enabled || !video) return

    let disposed = false
    const update = (patch: Partial<StreamState>) => {
      if (!disposed) setState((current) => ({ ...current, ...patch }))
    }

    const tracker = new Tracker()
    const latency = { server: new Ema(), device: new Ema() }
    const inFlight = { server: 0, device: 0 }
    const received: number[] = []
    let current: EngineKind | null = null
    let lowBattery = false
    let lastProbe = 0
    let frameCounter = 0
    let lastSentFrame = -1
    let capturing = false

    const server =
      mode === 'device'
        ? null
        : new ServerEngine((open) => {
            update({ serverOnline: open, error: open ? null : 'Server unreachable, retrying…' })
            if (open) trySend()
          })
    let device: DeviceEngine | null = null
    let deviceLoading = false

    const ensureDevice = () => {
      if (device || deviceLoading || !model) return
      deviceLoading = true
      update({ deviceLoading: true })
      loadDeviceModel(model)
        .then((provider) => {
          device = new DeviceEngine(provider)
          update({ deviceProvider: provider })
          trySend()
        })
        .catch((error: Error) => update({ error: `On-device model unavailable: ${error.message}` }))
        .finally(() => {
          deviceLoading = false
          update({ deviceLoading: false })
        })
    }

    const engines = (): { main: Engine | null; probe: Engine | null } => {
      const serverReady = server?.open ? server : null
      if (mode === 'server') return { main: serverReady, probe: null }
      if (mode === 'device') return { main: device, probe: null }

      const decision = chooseEngine({
        current,
        serverOnline: !!serverReady,
        deviceReady: !!device,
        serverMs: latency.server.value,
        deviceMs: latency.device.value,
        lowBattery,
      })
      if (decision.preloadDevice) ensureDevice()
      const main = decision.engine === 'device' ? device : decision.engine === 'server' ? serverReady : null
      const other = main === device ? serverReady : device
      return { main, probe: other && main ? other : null }
    }

    const capture = () => {
      const size = fitWithin({ width: video.videoWidth, height: video.videoHeight }, FRAME_MAX_SIDE)
      return createImageBitmap(video, {
        resizeWidth: size.width,
        resizeHeight: size.height,
        resizeQuality: 'medium',
      })
    }

    const run = async (engine: Engine, isProbe: boolean) => {
      inFlight[engine.kind]++
      const started = performance.now()
      try {
        let frame: ImageBitmap
        try {
          frame = await capture()
        } finally {
          capturing = false
        }
        const result = await engine.detect(frame)
        latency[engine.kind].add(performance.now() - started)
        if (disposed || isProbe) return

        const now = performance.now()
        received.push(now)
        while (now - received[0] > 1000) received.shift()
        current = engine.kind
        update({
          tracks: tracker.update(result.detections),
          frame: { width: result.width, height: result.height },
          engine: engine.kind,
          error: null,
          stats: {
            fps: received.length,
            latencyMs: Math.round(latency[engine.kind].value ?? 0),
            inferenceMs: result.inference_ms,
          },
        })
      } catch (error) {
        if (!disposed && !isProbe && engine.kind === 'device') update({ error: (error as Error).message })
      } finally {
        inFlight[engine.kind]--
        trySend()
      }
    }

    function trySend() {
      if (disposed || capturing || frameCounter === lastSentFrame) return
      if (!video || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || !video.videoWidth) return

      const { main, probe } = engines()
      const now = performance.now()
      if (probe && inFlight[probe.kind] === 0 && now - lastProbe > PROBE_INTERVAL_MS) {
        lastProbe = now
        capturing = true
        void run(probe, true)
        return
      }
      if (!main || inFlight[main.kind] >= main.maxInFlight) return
      capturing = true
      lastSentFrame = frameCounter
      void run(main, false)
    }

    // Only new camera frames are worth analysing.
    // requestVideoFrameCallback fires once per decoded frame (Safari 15.4+, Chromium, Firefox 132+).
    const perFrame = 'requestVideoFrameCallback' in video
    let frameHandle = 0
    const onFrame = () => {
      frameCounter++
      trySend()
      frameHandle = perFrame ? video.requestVideoFrameCallback(onFrame) : requestAnimationFrame(onFrame)
    }
    onFrame()

    if (mode === 'device') ensureDevice()

    // Battery-aware offloading (Chromium only; elsewhere assume plugged in).
    const nav = navigator as Navigator & {
      getBattery?: () => Promise<EventTarget & { level: number; charging: boolean }>
    }
    void nav.getBattery?.().then((battery) => {
      const refresh = () => (lowBattery = !battery.charging && battery.level < 0.2)
      refresh()
      battery.addEventListener('levelchange', refresh)
      battery.addEventListener('chargingchange', refresh)
    })

    return () => {
      disposed = true
      if (perFrame) video.cancelVideoFrameCallback(frameHandle)
      else cancelAnimationFrame(frameHandle)
      server?.close()
      setState(IDLE)
    }
    // Only the model's version matters (a new object with the same model must not restart).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, mode, modelVersion, videoRef])

  return state
}
