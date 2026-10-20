import type { Detection } from '../lib/api'
import { labelColor } from '../lib/detections'

interface Props {
  /** Tracks (with a stable `id`) or plain detections. */
  detections: (Detection & { id?: number })[]
  /** Size of the analysed image (only its ratio matters: boxes are normalised). */
  width: number
  height: number
  /** Must match the `object-fit` of the video / image underneath. */
  fit: 'cover' | 'contain'
  mirror?: boolean
}

/**
 * Draws the boxes as SVG over the media. `preserveAspectRatio` reproduces `object-fit`
 * exactly (slice = cover, meet = contain), so boxes stay aligned at any screen size.
 */
export function DetectionOverlay({ detections, width, height, fit, mirror = false }: Props) {
  if (!width || !height) return null

  const unit = Math.max(width, height)
  const stroke = Math.max(2, unit * 0.004)
  const font = Math.max(12, unit * 0.022)
  const pad = font * 0.35

  return (
    <svg
      className="detections"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio={fit === 'cover' ? 'xMidYMid slice' : 'xMidYMid meet'}
      aria-hidden="true"
    >
      {detections.map((d, i) => {
        const { x1, y1, x2, y2 } = d.box
        const x = (mirror ? 1 - x2 : x1) * width
        const y = y1 * height
        const w = (x2 - x1) * width
        const h = (y2 - y1) * height
        const color = labelColor(d.class_id)
        const text = `${d.label} ${Math.round(d.confidence * 100)}%`
        const tagHeight = font + pad * 2
        // Label above the box, or inside it when the box touches the top of the image.
        const tagY = y >= tagHeight ? y - tagHeight : y

        return (
          <g key={d.id ?? `${d.class_id}-${i}`}>
            <rect
              x={x}
              y={y}
              width={w}
              height={h}
              rx={stroke * 2}
              fill="none"
              stroke={color}
              strokeWidth={stroke}
            />
            <rect
              x={x - stroke / 2}
              y={tagY}
              width={text.length * font * 0.58 + pad * 2}
              height={tagHeight}
              rx={stroke * 2}
              fill={color}
            />
            <text x={x + pad} y={tagY + pad + font * 0.82} fontSize={font} className="detections__label">
              {text}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
