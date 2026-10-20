import { useEffect, useRef, useState } from 'react'
import type { DetectionResult, ModelInfo } from '../lib/api'
import { detectPhoto } from '../lib/detect-photo'
import { filterByConfidence } from '../lib/detections'
import type { EngineMode } from '../lib/policy'
import { encodeJpeg } from '../lib/image'
import { DetectionOverlay } from './DetectionOverlay'
import { DetectionSummary } from './DetectionSummary'

/** Phone photos are often 12 MP: no need to upload them at full size. */
const UPLOAD_MAX_SIDE = 1280

interface Photo {
  url: string
  result: DetectionResult | null
}

interface Props {
  minConfidence: number
  mode: EngineMode
  model: ModelInfo | null
}

export function PhotoView({ minConfidence, mode, model }: Props) {
  const [photo, setPhoto] = useState<Photo | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const requestRef = useRef<AbortController | null>(null)
  const urlRef = useRef<string | null>(null)

  const showImage = (image: Blob) => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current)
    urlRef.current = URL.createObjectURL(image)
    setPhoto({ url: urlRef.current, result: null })
  }

  // When leaving the view: cancel the pending request and release the image.
  useEffect(
    () => () => {
      requestRef.current?.abort()
      if (urlRef.current) URL.revokeObjectURL(urlRef.current)
    },
    [],
  )

  const analyse = async (file: File) => {
    if (!file.type.startsWith('image/')) {
      setError('This file is not an image.')
      return
    }
    requestRef.current?.abort()
    const controller = new AbortController()
    requestRef.current = controller
    setError(null)
    setLoading(true)

    try {
      // createImageBitmap applies EXIF orientation, so boxes match the displayed image.
      const bitmap = await createImageBitmap(file)
      const image = await encodeJpeg(bitmap, bitmap, { maxSide: UPLOAD_MAX_SIDE, quality: 0.9 })
      bitmap.close()

      if (controller.signal.aborted) return
      showImage(image)
      const result = await detectPhoto(image, mode, model, controller.signal)
      if (controller.signal.aborted) return
      setPhoto((current) => current && { ...current, result })
    } catch (err) {
      if (controller.signal.aborted) return
      setError(err instanceof Error ? err.message : 'Analysis failed.')
    } finally {
      if (requestRef.current === controller) setLoading(false)
    }
  }

  const onFiles = (files: FileList | null) => {
    const file = files?.[0]
    if (file) void analyse(file)
  }

  const detections = filterByConfidence(photo?.result?.detections ?? [], minConfidence)

  return (
    <>
      <section
        className={`stage stage--photo${dragging ? ' stage--drop' : ''}`}
        aria-label="Analysed photo"
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          onFiles(e.dataTransfer.files)
        }}
      >
        {photo ? (
          <>
            <img className="media media--contain" src={photo.url} alt="Analysed photo" />
            {photo.result && (
              <DetectionOverlay
                detections={detections}
                width={photo.result.width}
                height={photo.result.height}
                fit="contain"
              />
            )}
          </>
        ) : (
          <button className="overlay overlay--button" onClick={() => inputRef.current?.click()}>
            <svg viewBox="0 0 24 24" width="44" height="44" aria-hidden="true">
              <rect x="3.5" y="4.5" width="17" height="15" rx="2" fill="none" stroke="currentColor" strokeWidth="1.5" />
              <circle cx="9" cy="10" r="1.8" fill="none" stroke="currentColor" strokeWidth="1.5" />
              <path d="m4 17 5-5 4 4 2.5-2.5L20 18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
            </svg>
            <p>Choose or drop a photo</p>
          </button>
        )}

        {loading && (
          <div className="overlay overlay--dim">
            <span className="spinner" aria-label="Analysing" />
          </div>
        )}

        {photo?.result && !loading && (
          <div className="chip">
            {photo.result.width}×{photo.result.height} · AI {Math.round(photo.result.inference_ms)} ms
          </div>
        )}
      </section>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {photo?.result && !loading && <DetectionSummary detections={detections} />}

      <section className="controls">
        <input
          ref={inputRef}
          type="file"
          accept="image/*"
          hidden
          onChange={(e) => {
            onFiles(e.target.files)
            e.target.value = '' // allows picking the same photo again
          }}
        />
        <div className="actions">
          <button className="btn btn--start" onClick={() => inputRef.current?.click()} disabled={loading}>
            {photo ? 'Analyse another photo' : 'Choose a photo'}
          </button>
        </div>
      </section>
    </>
  )
}
