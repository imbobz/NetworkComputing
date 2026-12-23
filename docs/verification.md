# Prototype verification — 24 October 2026

Validated locally on Windows with Python 3.12.12. The environment is recorded by
`uv.lock`. These checks establish that the prototype runs; they are not the final
multi-device research evaluation.

- All 17 automated tests pass. They cover scheduler capacity, observed timing selection, fixed-worker
  behavior, heartbeat expiry, restarted sessions, concurrent camera requests, bounded
  deadlines, dispatch retries, malformed upstream responses, image validation, worker
  cancellation, and benchmark failure accounting.
- Ruff lint/format and JavaScript syntax checks pass.
- The PowerShell demo starts a manager and two automatically registering simulated workers.
- An isolated live cluster exercised round robin, resource-aware and static scheduling,
  with per-request CSV, summary JSON and resource samples exported for all three.
- Live round robin produced `a, b, a, b`. Killing the fast worker under resource-aware
  scheduling returned the next frame from the surviving worker on attempt 2. A restarted
  worker rejoined, and both workers re-registered after manager restarts.
- Actual pretrained YOLO11n inference ran on CPU against Ultralytics' packaged `bus.jpg`.
  Both direct worker and manager-mediated requests returned a bus and four person boxes.
- A short CPU replay exported real-inference benchmark measurements including overload
  rejections. Synthetic worker measurements are kept in separate output folders.
- Recorded video replay through the camera client exercised JPEG encoding, latest-frame
  replacement, headless delivery and dropped-frame reporting.
- Browser checks exercised live telemetry, file upload, simulated and actual detection
  overlays, desktop layout and a 390-pixel mobile layout without horizontal page overflow.
  The final page produced no browser console errors.

Generated local artifacts (excluded from version control):

- `benchmarks/results/verification/cluster/smoke-report.json`
- `benchmarks/results/verification/cluster/{round_robin,resource_aware,static}/`
- `benchmarks/results/verification/yolo-cpu/`
- `benchmarks/results/verification/dashboard-desktop.png`
- `benchmarks/results/verification/dashboard-mobile.png`

Reproduce the isolated cluster check with `python -m scripts.verify_cluster`. It uses
ports 8800–8802 by default and stops the process trees it launches. The webcam hardware,
CUDA inference, actual heterogeneous machines and network-partition experiments were
not exercised in this local validation. Follow `docs/evaluation.md` for the final study.
