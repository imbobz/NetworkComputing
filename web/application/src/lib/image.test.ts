import { describe, expect, it } from 'vitest'
import { fitWithin } from './image'

describe('fitWithin', () => {
  it('scales the longest side down', () => {
    expect(fitWithin({ width: 1920, height: 1080 }, 640)).toEqual({ width: 640, height: 360 })
    expect(fitWithin({ width: 720, height: 1280 }, 640)).toEqual({ width: 360, height: 640 })
  })

  it('never upscales', () => {
    expect(fitWithin({ width: 320, height: 240 }, 640)).toEqual({ width: 320, height: 240 })
  })
})
