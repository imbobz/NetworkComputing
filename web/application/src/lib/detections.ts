import type { Detection } from './api'

/** Stable color per class (golden angle: evenly spread hues). */
export function labelColor(classId: number): string {
  return `hsl(${Math.round((classId * 137.508) % 360)} 85% 62%)`
}

export function filterByConfidence(detections: Detection[], min: number): Detection[] {
  return detections.filter((d) => d.confidence >= min)
}

export interface LabelCount {
  label: string
  classId: number
  count: number
}

/** Object count per class, most frequent first. */
export function countByLabel(detections: Detection[]): LabelCount[] {
  const counts = new Map<number, LabelCount>()
  for (const d of detections) {
    const entry = counts.get(d.class_id)
    if (entry) entry.count++
    else counts.set(d.class_id, { label: d.label, classId: d.class_id, count: 1 })
  }
  return [...counts.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
}
