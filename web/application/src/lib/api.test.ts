import { describe, expect, it } from 'vitest'
import { streamUrl } from './api'

describe('streamUrl', () => {
  it('uses wss on https pages', () => {
    expect(streamUrl({ protocol: 'https:', host: '192.168.1.42' })).toBe('wss://192.168.1.42/api/ws')
  })

  it('uses ws on http pages', () => {
    expect(streamUrl({ protocol: 'http:', host: 'localhost:5173' })).toBe('ws://localhost:5173/api/ws')
  })
})
