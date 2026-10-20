# web

React + Vite PWA. In production it is built and served by Caddy (see [`Dockerfile`](./Dockerfile)
and [`Caddyfile`](./Caddyfile)).

## Prerequisite
- node >= 24
- npm >= 11

## Build & Run

- First install deps (from the repository root):
  - `npm install`
- Start the [server](../server/README.md), then run the dev server:
  - `npm run web:start`

The Vite dev server forwards `/api` (HTTP and WebSocket) to `http://localhost:8080`, the same path
as in production. Override it with `API_URL=http://host:port npm run web:start`.

## Checks

- `npm run web:lint` (oxlint), `npm run web:test` (vitest), `npm run web:build` (typecheck + build)

## Code

- `src/components/`: `LiveView` (camera + live detection), `PhotoView` (upload),
  `DetectionOverlay` (SVG boxes matching the media's `object-fit`), `DetectionSummary`,
  `EngineSelector`
- `src/hooks/`: `useCamera`, `useDetectionStream` (frame loop, engines, auto policy, tracking),
  `useServerInfo`, `useStoredState`
- `src/lib/`:
  - `engines.ts`: server engine (WebSocket, 2 frames in flight, reconnect) and device engine
  - `policy.ts`: offloading decision for auto mode (latency, availability, battery)
  - `tracker.ts`: IoU tracker with smoothing
  - `yolo.ts`: letterbox and box decoding, identical to the server's
  - `vision.ts`: promise API over the workers; `api.ts`: server API client and types
- `src/workers/`: `encoder.worker.ts` (JPEG encoding), `detector.worker.ts` (ONNX Runtime Web,
  loaded lazily: its ~25 MB of WebAssembly is only downloaded if on-device detection is used)

On-device inference uses WebGPU when available, otherwise multi-threaded WebAssembly. Threads
need cross-origin isolation, hence the `Cross-Origin-Opener-Policy` / `Cross-Origin-Embedder-Policy`
headers (set by Caddy in production and by Vite in development).
