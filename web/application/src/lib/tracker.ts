import type { Box, Detection } from './api'

export interface Track extends Detection {
  /** Stable while the object stays in view: smooth rendering and per-object identity. */
  id: number
}

interface State extends Track {
  misses: number
}

export interface TrackerOptions {
  /** Minimum overlap to consider a detection the same object as a track. */
  iouThreshold: number
  /** Weight of the new box (1 = no smoothing). */
  smoothing: number
  /** Frames a track survives without a match (hides one-frame dropouts). */
  maxMisses: number
}

const DEFAULTS: TrackerOptions = { iouThreshold: 0.3, smoothing: 0.6, maxMisses: 2 }

export function iou(a: Box, b: Box): number {
  const w = Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1)
  const h = Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1)
  if (w <= 0 || h <= 0) return 0
  const inter = w * h
  const area = (box: Box) => (box.x2 - box.x1) * (box.y2 - box.y1)
  return inter / (area(a) + area(b) - inter)
}

const mix = (from: number, to: number, t: number) => from + (to - from) * t

/**
 * Lightweight IoU tracker: matches each new detection to the existing box of the same class it
 * overlaps most, smooths the motion, and keeps briefly-missed objects. Runs on every result, so
 * it works the same whether the server or the device did the detection.
 */
export class Tracker {
  private tracks: State[] = []
  private nextId = 1
  private readonly options: TrackerOptions

  constructor(options: Partial<TrackerOptions> = {}) {
    this.options = { ...DEFAULTS, ...options }
  }

  update(detections: Detection[]): Track[] {
    const { iouThreshold, smoothing, maxMisses } = this.options
    const pairs: { t: number; d: number; overlap: number }[] = []
    this.tracks.forEach((track, t) =>
      detections.forEach((det, d) => {
        if (det.class_id !== track.class_id) return
        const overlap = iou(track.box, det.box)
        if (overlap >= iouThreshold) pairs.push({ t, d, overlap })
      }),
    )
    pairs.sort((a, b) => b.overlap - a.overlap)

    const matchedTracks = new Set<number>()
    const matchedDetections = new Set<number>()
    for (const { t, d } of pairs) {
      if (matchedTracks.has(t) || matchedDetections.has(d)) continue
      matchedTracks.add(t)
      matchedDetections.add(d)
      const track = this.tracks[t]
      const det = detections[d]
      track.box = {
        x1: mix(track.box.x1, det.box.x1, smoothing),
        y1: mix(track.box.y1, det.box.y1, smoothing),
        x2: mix(track.box.x2, det.box.x2, smoothing),
        y2: mix(track.box.y2, det.box.y2, smoothing),
      }
      track.confidence = det.confidence
      track.misses = 0
    }

    this.tracks = this.tracks.filter((track, t) => matchedTracks.has(t) || ++track.misses <= maxMisses)
    detections.forEach((det, d) => {
      if (!matchedDetections.has(d)) this.tracks.push({ ...det, id: this.nextId++, misses: 0 })
    })

    return this.tracks.map(({ misses: _misses, ...track }) => track)
  }

  reset(): void {
    this.tracks = []
  }
}
