# Collaborative Edge AI

Dynamic resource allocation for object detection across computers on a local network.
Camera clients send JPEG frames to a central resource manager. The manager assigns each
frame to an available compute worker; only the workers load the pretrained YOLO model.

The prototype includes automatic worker registration, CPU/RAM and optional NVIDIA GPU
telemetry, heartbeat expiry, three scheduling policies, bounded failover, a live dashboard,
and a reproducible load generator. It also includes an explicitly labeled **simulation
backend** that exercises the network without performing object recognition.

```mermaid
flowchart LR
    C[Camera client<br/>latest frame only] -->|JPEG · HTTP| M[Resource manager<br/>scheduler + registry]
    M --> A[YOLO worker A<br/>CPU]
    M --> B[YOLO worker B<br/>CPU or GPU]
    A -->|detections| M
    B -->|detections| M
    M -->|JSON| C
    A -. registration + heartbeat .-> M
    B -. registration + heartbeat .-> M
    D[Live dashboard] -->|metrics + test image| M
```

## Quick start on Windows

Use Python 3.11 or 3.12. Run commands from the project root.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,camera]"
```

If you use `uv`, the equivalent setup is:

```powershell
uv venv --python 3.12
uv pip install -e ".[dev,camera]"
```

Start a manager and two simulated workers with one command:

```powershell
.\scripts\demo.ps1
```

Open [the dashboard](http://127.0.0.1:8000). Upload a JPEG or PNG and run an inference.
The result displays a box labeled `SIMULATED`; it is a network test, not an AI detection.
The script keeps running until Ctrl+C, then stops the processes it started. Logs go to
`benchmarks/results/demo/`. An already occupied port causes the script to stop.

Alternatively, use three terminals with the environment activated:

```powershell
python -m manager.main --scheduler resource_aware
```

```powershell
python -m worker.main --worker-id worker_a --port 8001 --backend simulated --simulated-delay-ms 80
```

```powershell
python -m worker.main --worker-id worker_b --port 8002 --backend simulated --simulated-delay-ms 240
```

## Run actual object detection

Install the optional inference dependency **on each worker machine**:

```powershell
python -m pip install -e ".[yolo]"
python -m worker.main --worker-id worker_a --port 8001 --backend yolo --model yolo11n.pt --device cpu
```

The first launch may download the pretrained weights. A local `.pt` path also works;
workers register the exact `--model` string, so use the same string across machines.
For a compatible CUDA installation, use `--device 0`. Optional NVIDIA telemetry is
available with `python -m pip install -e ".[gpu]"`; missing GPU telemetry appears as
unknown and does not prevent inference. Select the PyTorch build appropriate to your
hardware before evaluating GPU performance.

Send a single image through the manager:

```powershell
python -m camera.camera_client --image "C:\data\test.jpg" --model yolo11n.pt
```

Use a webcam or replay a local video:

```powershell
python -m camera.camera_client --source 0 --model yolo11n.pt --fps 10
python -m camera.camera_client --source "C:\data\test.mp4" --model yolo11n.pt --headless --duration 30
```

The webcam client displays detections over the submitted frame; press **q** to quit.
Capture runs independently with a one-frame buffer. New frames replace old frames while
a request is running. Late results are discarded according to `--deadline-ms` (default
2,000). JSON log lines report capture-to-result latency and the number of dropped frames.
The camera package never imports YOLO or PyTorch.

For the first camera → worker experiment, bypass the manager:

```powershell
python -m camera.camera_client --direct --url http://127.0.0.1:8001 --image "C:\data\test.jpg"
```

## Use separate computers

On the manager machine, for example `192.168.1.10`:

```powershell
python -m manager.main --host 0.0.0.0 --port 8000
```

On a worker machine, for example `192.168.1.20`:

```powershell
python -m worker.main --host 0.0.0.0 --port 8001 --worker-id worker_a --manager http://192.168.1.10:8000 --advertise-url http://192.168.1.20:8001 --backend yolo
```

On the camera machine:

```powershell
python -m camera.camera_client --url http://192.168.1.10:8000 --source 0
```

Allow the chosen ports through the machines' local firewall. The advertised URL must
be reachable from the manager; `0.0.0.0` is a bind address, not a destination address.
Run this prototype on a trusted private LAN: registration and inference are unauthenticated.
Only one manager process should run for a cluster because the registry is in memory.
Worker processes also run with one Uvicorn process and one inference executor thread.

## Scheduling and overload behavior

Choose the policy when starting the manager:

| Policy | Selection | Purpose |
| --- | --- | --- |
| `round_robin` | Rotate through online, compatible workers with a free slot | Baseline |
| `resource_aware` | Minimize observed inference + transport cost, with a resource pressure penalty | Dynamic allocation |
| `static` | Use only `--static-worker worker_a` | Fixed assignment baseline |

All policies use the same capacity and freshness rules. There is one slot per worker
and at most one in-flight request per camera ID. Busy requests receive HTTP 429 instead
of entering an unbounded queue. The camera drops the frame and continues with a fresh
one. Resource-aware allocation adapts **new frames**; it does not migrate a running
YOLO computation. See [the scheduling design](docs/architecture.md).

Heartbeats arrive every 2 seconds. After 6 seconds without one, a worker is ineligible.
A dispatch failure immediately quarantines that worker for 3 seconds and retries another
compatible worker, within the original deadline and a default maximum of 2 attempts.
A static baseline deliberately stays bound to its chosen worker. Workers register again
after a manager restart. Requests already running during a manager crash are not durable.

## Benchmarks

Run the same source, offered FPS, camera count, deadlines, and worker settings for each policy.
Restart the manager between policies. Workers automatically re-register.

```powershell
python -m benchmarks.benchmark --synthetic --model simulated --cameras 4 --fps 5 --duration 20 --output benchmarks/results/resource-aware
```

For real YOLO experiments, replace `--synthetic` with the same `--video` or `--image`
on every run and use `--model yolo11n.pt`. Video replay loads up to 120 frames and cycles
through them deterministically. `--fps` sets replay rate rather than the video's native FPS.

Each output folder contains:

- `requests.csv`: one row for every offered frame, including client drops and HTTP errors.
- `summary.json`: successful request mean/P50/P95, completion ratio, throughput including
  request drain, worker distribution, and experiment settings.
- `resources.json`: periodic worker CPU/RAM/GPU and availability snapshots.

The benchmark keeps one request in flight per camera while preserving the offered
frame schedule. Frames offered during a pending request are recorded as `client_drop`.
Server 429s, timeouts, and failed requests remain in the denominator. Successful latency
alone is insufficient to compare overloaded runs. See [the experimental protocol](docs/evaluation.md).

### Automated experiments

`benchmarks.matrix` runs the whole protocol: it starts the workers once, restarts the manager
for every policy, warms up, rotates the policy order between repetitions, writes `matrix.csv`,
and can inject a worker crash. On Linux, `ID=DEVICE@CPUS` pins a worker to CPU cores
(`taskset`) so that co-located workers do not compete for the same cores.

```bash
python -m benchmarks.matrix --name yolo11n-hetero --image frame.jpg --model yolo11n.pt \
    --worker cpu=cpu@12-15 --worker gpu=0@1-4 --manager-cpus 6-7 \
    --policies static:cpu static:gpu round_robin resource_aware \
    --cameras 1 2 4 8 --repeats 3 --duration 30 --fps 10 \
    --fault-worker gpu --fault-cameras 4 --fault-duration 40 --fault-at 12 --restart-at 24
```

`benchmarks.overhead` measures the cost of the manager hop (direct worker request versus the
same request relayed by the manager), and `benchmarks.interference` checks whether a busy
co-located worker slows another one down.

### Project report

The report (`docs/report/Collaborative_Edge_AI_Report.pdf`) is generated from the aggregated
measurements in `docs/report/data/`:

```bash
pip install -e ".[report]"
python docs/report/collect.py        # refresh docs/report/data from benchmarks/results
python docs/report/build_report.py
```

## API

Interactive schemas are available at [API docs](http://127.0.0.1:8000/docs).

| Method | Manager endpoint | Purpose |
| --- | --- | --- |
| POST | `/workers/register` | Register worker model, URL, session and initial capacity |
| POST | `/workers/heartbeat` | Update resource telemetry and active work |
| GET | `/workers` | Registry, observed timings and current availability |
| POST | `/detect` | Multipart `image`, `camera_id`, `frame_id`, optional `model`, `deadline_ms` |
| GET | `/metrics` | Rolling manager latency/throughput, counters and recent detections |
| GET | `/health` | Manager liveness and scheduling policy |

Workers expose `POST /infer` with multipart `image`, `camera_id`, `frame_id`, and
`GET /health`. Images must be JPEG/PNG, at most 5 MiB and 20 megapixels. Bounding boxes
are `[x1, y1, x2, y2]` in submitted-image pixels. Responses include the actual backend,
worker and model. Manager 429 means busy, 503 means no available worker / failed retries,
and 504 means the frame deadline expired. The deadline begins inside the request handler;
it does not include the camera upload or multipart parsing.

## Development

```powershell
python -m pytest -q
ruff check .
ruff format --check .
python -m scripts.verify_cluster
```

`pyproject.toml` defines dependency ranges and the optional camera, YOLO, GPU, and dev
groups. `requirements.txt` installs the actual camera/YOLO runtime. The checked-in
`uv.lock` records the resolved environment; with uv, use `uv sync --extra dev --extra camera
--extra yolo` for that resolution.

```text
camera/       capture, latest-frame buffer, HTTP offload, result display
manager/      registry, scheduling, failover, metrics, dashboard hosting
worker/       model engine, serialized inference, resource heartbeat
shared/       validated request/response contracts and image validation
dashboard/    local live monitor and single-image inference UI
benchmarks/   deterministic load replay and measurement export
tests/        scheduling, concurrency, API, deadlines and cancellation tests
docs/         architecture, evaluation protocol, roadmap and project report
scripts/      one-command local simulation demo
```

Design references: [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/),
[Ultralytics prediction API](https://docs.ultralytics.com/modes/predict/), and
[Ultralytics thread safety](https://docs.ultralytics.com/guides/yolo-thread-safe-inference/).

See [local verification notes](docs/verification.md) for the checks already performed
and the hardware experiments still to run.
