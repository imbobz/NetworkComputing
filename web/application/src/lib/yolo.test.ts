import { describe, expect, it } from 'vitest'
import { letterboxLayout, toChw, toDetections } from './yolo'

describe('letterboxLayout', () => {
  it('matches the server: rectangular input padded to the stride', () => {
    // Same case as server/tests/test_imaging.py::test_letterbox_is_rectangular
    expect(letterboxLayout(1280, 720, 640)).toMatchObject({
      inputWidth: 640,
      inputHeight: 384,
      scale: 0.5,
      padX: 0,
      padY: 12,
    })
  })

  it('handles portrait frames', () => {
    expect(letterboxLayout(720, 1280, 640)).toMatchObject({ inputWidth: 384, inputHeight: 640, padX: 12 })
  })
})

describe('toChw', () => {
  it('converts RGBA pixels to planar RGB in [0, 1]', () => {
    const rgba = new Uint8ClampedArray([255, 0, 51, 255, 0, 255, 102, 255])
    const expected = [1, 0, 0, 1, 0.2, 0.4]
    toChw(rgba, 2, 1).forEach((value, i) => expect(value).toBeCloseTo(expected[i], 6))
  })
})

describe('toDetections', () => {
  it('maps boxes back to the source image, filters and clips', () => {
    const layout = letterboxLayout(1280, 720, 640)
    const output = [
      [0, 12, 320, 192, 0.9, 1], // top-left quarter
      [0, 0, 10, 10, 0.1, 0], // under the threshold
      [-5, 0, 700, 400, 0.5, 7], // overflowing, unknown label
      [0, 0, 0, 0, 0, 0], // padding row
    ].flat()
    const detections = toDetections(output, layout, ['person', 'bicycle'], 0.25)
    expect(detections).toHaveLength(2)
    expect(detections[0]).toEqual({
      label: 'bicycle',
      class_id: 1,
      confidence: 0.9,
      box: { x1: 0, y1: 0, x2: 0.5, y2: 0.5 },
    })
    expect(detections[1].label).toBe('class 7')
    expect(detections[1].box).toEqual({ x1: 0, y1: 0, x2: 1, y2: 1 })
  })
})
