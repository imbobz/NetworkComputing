# Network Computing & Edge Intelligence - Real-Time Object Detection

Recognise objects in photos and live video from a phone or a computer. The AI model runs on a
server, on the device itself, or on whichever is faster at the moment.

## Features

- **Live mode**: the camera stream is analysed in real time; tracked boxes are drawn over the video
  (front/back camera, mirror, live FPS / latency / engine in use).
- **Photo mode**: pick, take or drag & drop a photo.
- **Three engines** ("Run AI on"):
  - **Server**: frames go to the Python inference server over a WebSocket.
  - **This device**: the same model runs in the browser (ONNX Runtime Web, WebGPU or WebAssembly).
  - **Auto**: measures both and offloads to the faster one, falls back to the device when the
    server is unreachable, keeps the work on the server when the battery is low.
- Object tracking with smoothing (stable boxes and identities), confidence threshold, count per class.
- Installable **PWA** for desktop and mobile; on-device mode keeps working offline once loaded.
- Monitoring dashboard (Prometheus + Grafana).

## Architecture

```
 phone / browser (PWA)                       docker compose
 ──────────────────────────          ┌────────────────────────────────────────────────┐
  camera ─▶ frame (640 px) ─┐        │  web (Caddy)          HTTPS, HTTP/3, static PWA │
                            │ WSS    │    /api/* ──▶ server (FastAPI + ONNX Runtime)   │
  auto policy ─┬─ server ───┴──────▶ │               decode ▶ batcher ▶ model (ONNX)   │
               │                     │               /metrics ◀── prometheus ◀ grafana │
               └─ device: ONNX Runtime Web in a worker (same model file)              │
                     (WebGPU / WASM) └────────────────────────────────────────────────┘
  results ─▶ tracker ─▶ SVG overlay
```

| Service      | Stack                                        | Role                                        |
|--------------|----------------------------------------------|---------------------------------------------|
| `web`        | React + Vite PWA, served by Caddy            | UI, HTTPS (needed for the camera), gateway  |
| `server`     | Python 3.13, FastAPI, ONNX Runtime, Pillow   | Inference (REST + WebSocket), metrics       |
| `prometheus` | optional (`monitoring` profile)              | Scrapes `server:8080/metrics`               |
| `grafana`    | optional (`monitoring` profile)              | Dashboard on <http://localhost:3000>        |

Only `web` is public; the API shares its origin (no CORS, one certificate) and `/metrics` stays on the
internal network.

### How it is fast

- **One model file everywhere.** At image build time, Ultralytics weights are exported once to ONNX,
  with NMS inside the graph. The server runs it with ONNX Runtime: no PyTorch in the image
  (≈490 MB instead of several GB), and the browser runs the very same file.
- **Rectangular inference.** A 16:9 frame is processed at 640×384 instead of 640×640 (~35% faster).
- **Dynamic batching.** Frames from concurrent streams arriving within `BATCH_WAIT_MS` share one
  model run (8 streams: ~2× the total throughput of one-by-one on CPU, much more on GPU).
- **Pipelined stream.** Each client keeps 2 frames in flight, so the network and the model overlap
  (+20% FPS for one stream). Results come back in order; the rate adapts to the slowest link.
- **Cheap frames.** The browser grabs one frame per *new* camera frame (`requestVideoFrameCallback`),
  downscales it on the GPU (`createImageBitmap`), and encodes the JPEG in a worker. The server decodes
  large JPEGs directly at reduced scale (DCT scaling).

### Safety limits

Upload size (`MAX_IMAGE_MB`), image dimensions checked from the header *before* decoding
(`MAX_IMAGE_PIXELS`, so a small file declaring a huge picture cannot exhaust memory), concurrent
streams (`MAX_STREAMS`, close code 1013), idle streams closed after `STREAM_IDLE_TIMEOUT`.

## Run everything with Docker

Requires Docker with Compose v2 and BuildKit (`buildx`).

```sh
cp .env.example .env          # optional, every value has a default
npm run up                    # docker compose up -d --build
```

Then open <https://localhost>. The model is baked into the image at build time (change it with
`MODEL_NAME`, e.g. `yolo26s`), so the server starts in seconds and needs no internet access.

**From a phone on the same network:** set `SITE_ADDRESS=localhost, <your-LAN-IP>` in `.env`, run
`npm run up` again, and open `https://<your-LAN-IP>`. The certificate comes from Caddy's local CA:
accept the warning, or install the root CA on the phone to make it trusted (required to install
the PWA):

```sh
docker compose cp web:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
```

**NVIDIA GPU:** `npm run up:gpu`. Docker needs the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
to pass the GPU to containers; without it, startup fails with
`could not select device driver "nvidia" with capabilities: [[gpu]]`. On Arch Linux:

```sh
sudo pacman -S nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker   # registers the runtime in /etc/docker/daemon.json
sudo systemctl restart docker
docker run --rm --gpus all ubuntu nvidia-smi         # should list your GPU
```

(Ubuntu/Debian/Fedora: install `nvidia-container-toolkit` from NVIDIA's repository, then the same
last three commands.)

**Monitoring:** `npm run monitoring`, then open <http://localhost:3000>.

Other commands: `npm run logs`, `npm run down` (`docker compose down -v` also deletes certificates
and metrics).

## API

| Method | Path              | Description                                                             |
|--------|-------------------|-------------------------------------------------------------------------|
| GET    | `/api/health`     | Liveness (OK once the model is loaded)                                  |
| GET    | `/api/model`      | Model name, device, labels, input size, version, ONNX file URL          |
| GET    | `/api/model/file` | The ONNX model (`?v=<version>` URLs are cached forever)                 |
| POST   | `/api/detect`     | Multipart `image` file → detections                                     |
| WS     | `/api/ws`         | Binary JPEG/WebP frames in, one JSON result per frame out, in order     |
| GET    | `/api/docs`       | Interactive OpenAPI docs                                                |

Boxes are normalised to `[0, 1]`, so the client can draw them at any display size.

```sh
curl -k -F image=@server/tests/assets/bus.jpg https://localhost/api/detect
```

## Project layout

```
.
├── compose.yaml              # orchestration (compose.gpu.yaml: NVIDIA override)
├── .env.example              # every configurable value
├── server/                   # Python inference server
│   ├── application/
│   │   ├── app.py, api.py    #   app factory, routes (REST, WebSocket, model file)
│   │   ├── detector.py       #   decode → batcher → model → boxes
│   │   ├── batcher.py        #   dynamic batching
│   │   ├── imaging.py        #   safe decoding, letterbox, box mapping
│   │   ├── model.py          #   ONNX Runtime session (CPU / CUDA / TensorRT)
│   │   ├── export.py         #   .pt → ONNX (build time only)
│   │   └── metrics.py        #   Prometheus metrics
│   ├── tests/
│   └── Dockerfile            #   export stage (PyTorch) → runtime image (no PyTorch)
├── web/
│   ├── application/src/
│   │   ├── components/       #   LiveView, PhotoView, DetectionOverlay, EngineSelector…
│   │   ├── hooks/            #   useCamera, useDetectionStream (frame loop + auto policy)…
│   │   ├── lib/              #   engines, tracker, policy, YOLO pre/post-processing, API client
│   │   └── workers/          #   JPEG encoder, on-device detector (ONNX Runtime Web)
│   ├── Caddyfile             #   HTTPS, static files, /api proxy, security & isolation headers
│   └── Dockerfile
├── monitoring/               # Prometheus config, Grafana datasource + dashboard
└── .github/                  # CI (lint, tests, build, Docker smoke test), Dependabot
```

## Development without Docker

### - [Server](./server/README.md)
### - [Web](./web/README.md)

## Checks

```sh
npm run web:lint && npm run web:test && npm run web:build      # web
cd server && uv run ruff check . && uv run pytest              # server
```

The same checks run on every push and pull request, plus a Docker build and smoke test of the
whole stack. Dependabot keeps npm, uv, Docker and GitHub Actions dependencies up to date.
