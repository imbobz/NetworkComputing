import { useState } from 'react'
import { EngineSelector } from './components/EngineSelector'
import { LiveView } from './components/LiveView'
import { PhotoView } from './components/PhotoView'
import { useServerInfo } from './hooks/useServerInfo'
import { useStoredState } from './hooks/useStoredState'
import type { EngineMode } from './lib/policy'
import './App.css'

type View = 'live' | 'photo'

const VIEWS: { id: View; label: string }[] = [
  { id: 'live', label: 'Live' },
  { id: 'photo', label: 'Photo' },
]

const ENGINE_MODES: EngineMode[] = ['auto', 'server', 'device']

export default function App() {
  const [view, setView] = useState<View>('live')
  const [mode, setMode] = useStoredState<EngineMode>('engine-mode', 'auto', ENGINE_MODES)
  const [minConfidence, setMinConfidence] = useState(0.4)
  const server = useServerInfo()

  const badge =
    server.online === null
      ? { state: 'starting', text: 'Connecting…' }
      : server.online
        ? { state: 'live', text: server.info ? `${server.info.name} · ${server.info.device}` : 'Online' }
        : { state: 'error', text: 'Server offline' }

  return (
    <main className="app">
      <header className="header">
        <h1>Object Detection</h1>
        <span className={`badge badge--${badge.state}`} title="Model used by the server">
          <i />
          {badge.text}
        </span>
      </header>

      <nav className="tabs" role="tablist" aria-label="View">
        {VIEWS.map(({ id, label }) => (
          <button
            key={id}
            role="tab"
            aria-selected={view === id}
            className={view === id ? 'tab tab--active' : 'tab'}
            onClick={() => setView(id)}
          >
            {label}
          </button>
        ))}
      </nav>

      {/* Switching tabs unmounts the live view, which releases the camera and the stream. */}
      {view === 'live' ? (
        <LiveView minConfidence={minConfidence} mode={mode} model={server.info} />
      ) : (
        <PhotoView minConfidence={minConfidence} mode={mode} model={server.info} />
      )}

      <section className="settings">
        <EngineSelector value={mode} onChange={setMode} />
        <label className="setting">
          <span className="setting__label">
            Minimum confidence <b>{Math.round(minConfidence * 100)}%</b>
          </span>
          <input
            type="range"
            min={0.25}
            max={0.95}
            step={0.05}
            value={minConfidence}
            onChange={(e) => setMinConfidence(Number(e.target.value))}
          />
        </label>
      </section>
    </main>
  )
}
