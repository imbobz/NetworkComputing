import { useEffect, useRef, useState } from 'react'
import { useCamera } from '../hooks/useCamera'
import { type StreamState, useDetectionStream } from '../hooks/useDetectionStream'
import type { ModelInfo } from '../lib/api'
import { filterByConfidence } from '../lib/detections'
import type { EngineMode } from '../lib/policy'
import { DetectionOverlay } from './DetectionOverlay'
import { DetectionSummary } from './DetectionSummary'

function cameraLabel(device: MediaDeviceInfo, index: number): string {
  return device.label || `Camera ${index + 1}`
}

function engineLabel({ engine, deviceProvider }: StreamState): string {
  if (engine === 'server') return 'server'
  if (engine === 'device') return `device · ${deviceProvider === 'webgpu' ? 'WebGPU' : 'WASM'}`
  return ''
}

function streamNotice(stream: StreamState, mode: EngineMode): string | null {
  if (stream.deviceLoading) return 'Loading the on-device model…'
  if (stream.engine) return null
  if (mode === 'device') return stream.deviceProvider ? null : 'Preparing on-device detection…'
  return 'Connecting…'
}

interface Props {
  minConfidence: number
  mode: EngineMode
  model: ModelInfo | null
}

export function LiveView({ minConfidence, mode, model }: Props) {
  const { supported, devices, selectedId, stream, status, error, info, start, stop, select } =
    useCamera()
  const videoRef = useRef<HTMLVideoElement>(null)
  // Actual video size (track settings are wrong in portrait on iOS).
  const [videoSize, setVideoSize] = useState({ width: 0, height: 0 })
  // null = automatic (mirrored for a front camera), otherwise the user's choice.
  const [mirrorChoice, setMirrorChoice] = useState<boolean | null>(null)
  const [detecting, setDetecting] = useState(true)

  const live = status === 'live'
  const starting = status === 'starting'
  const mirror = mirrorChoice ?? info?.facing === 'user'

  const detection = useDetectionStream(videoRef, { enabled: live && detecting, mode, model })
  const detections = filterByConfidence(detection.tracks, minConfidence)
  const notice = detecting ? streamNotice(detection, mode) : null

  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    video.srcObject = stream
    if (stream) void video.play().catch(() => {})
  }, [stream])

  const updateSize = () => {
    const video = videoRef.current
    if (video) setVideoSize({ width: video.videoWidth, height: video.videoHeight })
  }

  const { stats } = detection

  return (
    <>
      <section
        className="stage"
        aria-label="Camera preview"
        style={live && videoSize.width ? { aspectRatio: `${videoSize.width} / ${videoSize.height}` } : undefined}
      >
        <video
          ref={videoRef}
          className={mirror ? 'media media--mirror' : 'media'}
          autoPlay
          playsInline
          muted
          onLoadedMetadata={updateSize}
          onResize={updateSize}
        />

        {live && detecting && detection.frame && (
          <DetectionOverlay
            detections={detections}
            width={detection.frame.width}
            height={detection.frame.height}
            fit="cover"
            mirror={mirror}
          />
        )}

        {!live && (
          <div className="overlay">
            {starting ? (
              <span className="spinner" aria-label="Loading" />
            ) : (
              <>
                <svg viewBox="0 0 24 24" width="44" height="44" aria-hidden="true">
                  <path
                    d="M4 8a2 2 0 0 1 2-2h1.6l1-1.5A1 1 0 0 1 9.4 4h5.2a1 1 0 0 1 .8.5l1 1.5H18a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8Z"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.5"
                    strokeLinejoin="round"
                  />
                  <circle cx="12" cy="13" r="3.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
                </svg>
                <p>Start the camera to begin detection</p>
              </>
            )}
          </div>
        )}

        {live && (
          <div className="chip">
            {videoSize.width}×{videoSize.height}
            {detecting && stats && (
              <>
                {' · '}
                {stats.fps} fps · {stats.latencyMs} ms
                <span className="chip__muted"> · {engineLabel(detection)}</span>
              </>
            )}
            {notice && <span className="chip__muted"> · {notice}</span>}
          </div>
        )}
      </section>

      {(error || detection.error) && (
        <p className="error" role="alert">
          {error ?? detection.error}
        </p>
      )}

      {live && detecting && <DetectionSummary detections={detections} />}

      <section className="controls">
        <label className="field">
          <span>Camera</span>
          <select
            value={selectedId}
            onChange={(e) => select(e.target.value)}
            disabled={!supported || devices.length === 0}
          >
            {devices.length === 0 && <option value="">Allow camera access to list cameras</option>}
            {devices.map((d, i) => (
              <option key={d.deviceId || i} value={d.deviceId}>
                {cameraLabel(d, i)}
              </option>
            ))}
          </select>
        </label>

        <div className="actions">
          {live || starting ? (
            <button className="btn btn--stop" onClick={stop}>
              Stop
            </button>
          ) : (
            <button
              className="btn btn--start"
              onClick={() => void start(selectedId || undefined)}
              disabled={!supported}
            >
              Start camera
            </button>
          )}

          <label className="toggle">
            <input type="checkbox" checked={detecting} onChange={(e) => setDetecting(e.target.checked)} />
            <span>Detection</span>
          </label>

          <label className="toggle">
            <input
              type="checkbox"
              checked={mirror}
              onChange={(e) => setMirrorChoice(e.target.checked)}
            />
            <span>Mirror</span>
          </label>
        </div>
      </section>

      {!supported && (
        <p className="hint">
          Camera unavailable: open this page over HTTPS (or on localhost) in a recent browser.
        </p>
      )}
    </>
  )
}
