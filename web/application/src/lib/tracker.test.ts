import { describe, expect, it } from 'vitest'
import type { Detection } from './api'
import { iou, Tracker } from './tracker'

const det = (classId: number, x: number, confidence = 0.9): Detection => ({
  label: `c${classId}`,
  class_id: classId,
  confidence,
  box: { x1: x, y1: 0.1, x2: x + 0.2, y2: 0.5 },
})

describe('iou', () => {
  it('is 1 for identical boxes and 0 for disjoint ones', () => {
    const a = det(0, 0.1).box
    expect(iou(a, a)).toBeCloseTo(1)
    expect(iou(a, det(0, 0.6).box)).toBe(0)
  })
})

describe('Tracker', () => {
  it('keeps the same id while an object moves', () => {
    const tracker = new Tracker()
    const [first] = tracker.update([det(0, 0.1)])
    const [second] = tracker.update([det(0, 0.13)])
    expect(second.id).toBe(first.id)
  })

  it('smooths the motion', () => {
    const tracker = new Tracker({ smoothing: 0.5 })
    tracker.update([det(0, 0.1)])
    const [moved] = tracker.update([det(0, 0.14)])
    expect(moved.box.x1).toBeCloseTo(0.12)
  })

  it('does not match different classes', () => {
    const tracker = new Tracker()
    const [cat] = tracker.update([det(0, 0.1)])
    const tracks = tracker.update([det(1, 0.1)])
    expect(tracks.map((t) => t.id)).toContain(cat.id) // kept briefly as missed
    expect(tracks.find((t) => t.class_id === 1)?.id).not.toBe(cat.id)
  })

  it('hides one-frame dropouts, then forgets the object', () => {
    const tracker = new Tracker({ maxMisses: 2 })
    const [track] = tracker.update([det(0, 0.1)])
    expect(tracker.update([])).toHaveLength(1)
    expect(tracker.update([])).toHaveLength(1)
    expect(tracker.update([])).toHaveLength(0)
    expect(tracker.update([det(0, 0.1)])[0].id).not.toBe(track.id)
  })

  it('matches each detection once (greedy by overlap)', () => {
    const tracker = new Tracker()
    tracker.update([det(0, 0.1), det(0, 0.5)])
    const tracks = tracker.update([det(0, 0.11), det(0, 0.52)])
    expect(new Set(tracks.map((t) => t.id)).size).toBe(2)
    expect(tracks).toHaveLength(2)
  })
})
