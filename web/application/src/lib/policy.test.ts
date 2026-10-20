import { describe, expect, it } from 'vitest'
import { chooseEngine, Ema, type PolicyState, SLOW_SERVER_MS } from './policy'

const base: PolicyState = {
  current: 'server',
  serverOnline: true,
  deviceReady: true,
  serverMs: 50,
  deviceMs: 50,
  lowBattery: false,
}

describe('chooseEngine', () => {
  it('falls back to the device when the server is offline', () => {
    expect(chooseEngine({ ...base, serverOnline: false })).toEqual({ engine: 'device', preloadDevice: true })
    expect(chooseEngine({ ...base, serverOnline: false, deviceReady: false }).engine).toBeNull()
  })

  it('switches only when the other engine is clearly faster', () => {
    expect(chooseEngine({ ...base, deviceMs: 45 }).engine).toBe('server')
    expect(chooseEngine({ ...base, deviceMs: 30 }).engine).toBe('device')
    expect(chooseEngine({ ...base, current: 'device', serverMs: 45 }).engine).toBe('device')
    expect(chooseEngine({ ...base, current: 'device', serverMs: 30 }).engine).toBe('server')
  })

  it('keeps work on the server on low battery', () => {
    expect(chooseEngine({ ...base, deviceMs: 10, lowBattery: true }).engine).toBe('server')
  })

  it('preloads the device model only when the server is slow', () => {
    const fresh = { ...base, deviceReady: false, deviceMs: null }
    expect(chooseEngine(fresh).preloadDevice).toBe(false)
    expect(chooseEngine({ ...fresh, serverMs: SLOW_SERVER_MS + 1 })).toEqual({
      engine: 'server',
      preloadDevice: true,
    })
  })
})

describe('Ema', () => {
  it('starts at the first sample and moves gradually', () => {
    const ema = new Ema(0.5)
    expect(ema.add(100)).toBe(100)
    expect(ema.add(200)).toBe(150)
  })
})
