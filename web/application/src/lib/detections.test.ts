import { describe, expect, it } from 'vitest'
import type { Detection } from './api'
import { countByLabel, filterByConfidence, labelColor } from './detections'

const box = { x1: 0, y1: 0, x2: 1, y2: 1 }
const det = (label: string, class_id: number, confidence: number): Detection => ({
  label,
  class_id,
  confidence,
  box,
})

describe('detections', () => {
  const detections = [det('person', 0, 0.9), det('car', 2, 0.3), det('person', 0, 0.5)]

  it('filters by confidence', () => {
    expect(filterByConfidence(detections, 0.5).map((d) => d.confidence)).toEqual([0.9, 0.5])
  })

  it('counts by label, most frequent first', () => {
    expect(countByLabel(detections)).toEqual([
      { label: 'person', classId: 0, count: 2 },
      { label: 'car', classId: 2, count: 1 },
    ])
  })

  it('gives each class a stable, distinct color', () => {
    expect(labelColor(5)).toBe(labelColor(5))
    expect(labelColor(0)).not.toBe(labelColor(1))
  })
})
