import type { EngineMode } from '../lib/policy'

const OPTIONS: { id: EngineMode; label: string; hint: string }[] = [
  { id: 'auto', label: 'Auto', hint: 'Fastest of server and device, device when offline' },
  { id: 'server', label: 'Server', hint: 'Frames are sent to the inference server' },
  { id: 'device', label: 'This device', hint: 'The model runs in the browser (WebGPU / WebAssembly)' },
]

export function EngineSelector({
  value,
  onChange,
}: {
  value: EngineMode
  onChange: (mode: EngineMode) => void
}) {
  return (
    <div className="setting">
      <span className="setting__label">Run AI on</span>
      <div className="segmented" role="radiogroup" aria-label="Run AI on">
        {OPTIONS.map(({ id, label, hint }) => (
          <button
            key={id}
            role="radio"
            aria-checked={value === id}
            title={hint}
            className={value === id ? 'segmented__item segmented__item--active' : 'segmented__item'}
            onClick={() => onChange(id)}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  )
}
