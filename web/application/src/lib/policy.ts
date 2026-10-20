export type EngineKind = 'server' | 'device'
/** `auto` picks the faster engine from live measurements. */
export type EngineMode = 'auto' | EngineKind

export interface PolicyState {
  current: EngineKind | null
  serverOnline: boolean
  deviceReady: boolean
  /** Smoothed round trip of each engine, null until measured. */
  serverMs: number | null
  deviceMs: number | null
  lowBattery: boolean
}

export interface PolicyDecision {
  engine: EngineKind | null
  /** Download the on-device model in the background, to measure it or as a fallback. */
  preloadDevice: boolean
}

/** Above this round trip, it is worth checking whether the device is faster. */
export const SLOW_SERVER_MS = 120
/** Switch only when the other engine is clearly faster, to avoid flip-flopping. */
const SWITCH_MARGIN = 0.8

/**
 * Offloading decision for `auto` mode:
 * - server unreachable → run on the device;
 * - battery low and not charging → keep the work on the server;
 * - otherwise use whichever is faster, with hysteresis.
 */
export function chooseEngine(state: PolicyState): PolicyDecision {
  const { current, serverOnline, deviceReady, serverMs, deviceMs, lowBattery } = state

  if (!serverOnline) return { engine: deviceReady ? 'device' : null, preloadDevice: true }
  if (lowBattery || !deviceReady || serverMs === null || deviceMs === null) {
    return {
      engine: 'server',
      preloadDevice: !lowBattery && !deviceReady && serverMs !== null && serverMs > SLOW_SERVER_MS,
    }
  }
  const clearlyFaster = (a: number, b: number) => a < b * SWITCH_MARGIN
  const engine =
    current === 'device'
      ? clearlyFaster(serverMs, deviceMs)
        ? 'server'
        : 'device'
      : clearlyFaster(deviceMs, serverMs)
        ? 'device'
        : 'server'
  return { engine, preloadDevice: false }
}

/** Exponential moving average, for latencies that react quickly but ignore one-off spikes. */
export class Ema {
  value: number | null = null
  private readonly weight: number

  constructor(weight = 0.2) {
    this.weight = weight
  }

  add(sample: number): number {
    this.value = this.value === null ? sample : this.value + (sample - this.value) * this.weight
    return this.value
  }
}
