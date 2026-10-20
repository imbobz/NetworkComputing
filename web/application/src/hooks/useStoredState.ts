import { useState } from 'react'

/** useState persisted in localStorage, restricted to known values. */
export function useStoredState<T extends string>(key: string, fallback: T, allowed: readonly T[]) {
  const [value, setValue] = useState<T>(() => {
    const stored = localStorage.getItem(key) as T | null
    return stored && allowed.includes(stored) ? stored : fallback
  })
  const set = (next: T) => {
    localStorage.setItem(key, next)
    setValue(next)
  }
  return [value, set] as const
}
