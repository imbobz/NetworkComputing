# Server

FastAPI + ONNX Runtime inference server. Configuration comes from environment variables (or a
`server/.env` file); see [`config.py`](./application/config.py) and the root `.env.example`.

## Prerequisite
- Python 3.13+
- [uv](https://docs.astral.sh/uv/)

## Build and run

```sh
cd server
uv sync --extra cpu --group export   # or --extra gpu (NVIDIA)
uv run export-model yolo26n          # .pt → models/yolo26n.onnx (any Ultralytics weights)
uv run server                        # http://localhost:8080/api/docs
```

The `export` group (PyTorch + Ultralytics) is only needed to produce the ONNX file; the server
itself runs without it. If the ONNX file is missing and the group is installed, the server exports
it on startup.

## Tests and lint

```sh
uv run pytest                  # the end-to-end test is skipped until the model is exported
uv run ruff check . && uv run ruff format .
```

## Code

| File | Role |
|------|------|
| `application/app.py`      | App factory: loads the model, starts the batcher (injectable for tests) |
| `application/api.py`      | Routes: health, model info/file, `/api/detect`, `/api/ws` (pipelined, limited) |
| `application/detector.py` | decode → letterbox → batcher → boxes; metrics per image |
| `application/batcher.py`  | Dynamic batching of concurrent requests |
| `application/imaging.py`  | Safe decoding (pixel limit before decoding, EXIF, JPEG draft), letterbox |
| `application/model.py`    | ONNX Runtime session, execution providers, labels from metadata |
| `application/export.py`   | `export-model`: Ultralytics weights → ONNX with NMS, dynamic shapes |
| `application/metrics.py`  | Prometheus metrics and HTTP middleware (`/metrics`) |
| `application/schemas.py`  | Response models (the API contract, mirrored in `web/.../lib/api.ts`) |

After changing dependencies in `pyproject.toml`, run `uv lock` and commit `uv.lock`.
