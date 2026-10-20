import { useEffect, useState } from 'react'
import { fetchModelInfo, type ModelInfo } from '../lib/api'

const RETRY_MS = 5000

/** Model information; retries while the server is unreachable. */
export function useServerInfo() {
  const [info, setInfo] = useState<ModelInfo | null>(null)
  const [online, setOnline] = useState<boolean | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    let timer: number | undefined

    const load = async () => {
      try {
        setInfo(await fetchModelInfo(controller.signal))
        setOnline(true)
      } catch {
        if (controller.signal.aborted) return
        setOnline(false)
        timer = window.setTimeout(load, RETRY_MS)
      }
    }
    void load()

    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])

  return { info, online }
}
