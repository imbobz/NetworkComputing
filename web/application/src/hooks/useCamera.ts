import { useCallback, useEffect, useRef, useState } from 'react'

export type CameraStatus = 'idle' | 'starting' | 'live' | 'error'

export interface CameraInfo {
  width: number
  height: number
  frameRate: number
  facing: string | null
}

function describeError(err: unknown): string {
  const name = err instanceof DOMException ? err.name : ''
  switch (name) {
    case 'NotAllowedError':
      return 'Camera access denied. Allow it in your browser settings, then try again.'
    case 'NotFoundError':
      return 'No camera found on this device.'
    case 'NotReadableError':
      return 'The camera is being used by another application.'
    case 'OverconstrainedError':
      return 'This camera is no longer available. Choose another one.'
    case 'SecurityError':
      return 'The camera requires a secure connection (HTTPS or localhost).'
    default:
      return err instanceof Error ? err.message : 'Unknown error.'
  }
}

export function useCamera() {
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [status, setStatus] = useState<CameraStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const [info, setInfo] = useState<CameraInfo | null>(null)

  const streamRef = useRef<MediaStream | null>(null)
  const requestRef = useRef(0)

  const supported =
    typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return
    const all = await navigator.mediaDevices.enumerateDevices()
    setDevices(all.filter((d) => d.kind === 'videoinput'))
  }, [])

  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
  }, [])

  const start = useCallback(
    async (deviceId?: string) => {
      if (!supported) {
        setStatus('error')
        setError('This browser does not support camera access.')
        return
      }

      const request = ++requestRef.current
      releaseStream()
      setStream(null)
      setInfo(null)
      setError(null)
      setStatus('starting')

      try {
        const next = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: {
            ...(deviceId
              ? { deviceId: { exact: deviceId } }
              : { facingMode: { ideal: 'environment' } }),
            width: { ideal: 1280 },
            height: { ideal: 720 },
          },
        })

        // A newer request took over: release this stream.
        if (request !== requestRef.current) {
          next.getTracks().forEach((t) => t.stop())
          return
        }

        streamRef.current = next
        const track = next.getVideoTracks()[0]
        const settings = track.getSettings()

        track.addEventListener('ended', () => {
          if (streamRef.current !== next) return
          releaseStream()
          setStream(null)
          setInfo(null)
          setStatus('idle')
          setError('The camera was disconnected.')
        })

        setStream(next)
        setSelectedId(settings.deviceId ?? deviceId ?? '')
        setInfo({
          width: settings.width ?? 0,
          height: settings.height ?? 0,
          frameRate: Math.round(settings.frameRate ?? 0),
          facing: settings.facingMode ?? null,
        })
        setStatus('live')

        // Camera names are only exposed once permission is granted.
        await refreshDevices()
      } catch (err) {
        if (request !== requestRef.current) return
        setStatus('error')
        setError(describeError(err))
      }
    },
    [supported, releaseStream, refreshDevices],
  )

  const stop = useCallback(() => {
    requestRef.current++
    releaseStream()
    setStream(null)
    setInfo(null)
    setStatus('idle')
  }, [releaseStream])

  const select = useCallback(
    (deviceId: string) => {
      setSelectedId(deviceId)
      if (streamRef.current || status === 'starting') void start(deviceId)
    },
    [start, status],
  )

  // Initial list + cameras being plugged in / unplugged.
  useEffect(() => {
    if (!supported) return
    const md = navigator.mediaDevices
    let active = true
    const load = () =>
      md.enumerateDevices().then((all) => {
        if (active) setDevices(all.filter((d) => d.kind === 'videoinput'))
      })
    void load()
    md.addEventListener('devicechange', load)
    return () => {
      active = false
      md.removeEventListener('devicechange', load)
    }
  }, [supported])

  // Release the camera when the component unmounts.
  useEffect(() => releaseStream, [releaseStream])

  return { supported, devices, selectedId, stream, status, error, info, start, stop, select }
}
