import type { CSSProperties } from 'react'
import type { Detection } from '../lib/api'
import { countByLabel, labelColor } from '../lib/detections'

export function DetectionSummary({ detections }: { detections: Detection[] }) {
  const counts = countByLabel(detections)

  return (
    <section className="summary" aria-live="polite" aria-label="Detected objects">
      {counts.length === 0 ? (
        <p className="summary__empty">No objects detected</p>
      ) : (
        <ul className="summary__list">
          {counts.map(({ label, classId, count }) => (
            <li key={classId} className="tag" style={{ '--tag-color': labelColor(classId) } as CSSProperties}>
              <i />
              {label}
              {count > 1 && <b>×{count}</b>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
