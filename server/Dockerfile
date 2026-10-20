# syntax=docker/dockerfile:1

ARG PYTHON_IMAGE=python:3.13.18-slim-trixie

# ------------------------------------------------------------------ base ---
FROM ${PYTHON_IMAGE} AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src

# ---------------------------------------------------------------- export ---
# PyTorch + Ultralytics live only in this stage: they turn the weights into ONNX, then are thrown away.
FROM base AS export
ARG MODEL_NAME=yolo26n
ENV YOLO_CONFIG_DIR=/tmp/ultralytics YOLO_AUTOINSTALL=false
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-default-groups --group export --no-install-project
COPY application/export.py application/export.py
# Downloaded weights are cached between builds.
RUN --mount=type=cache,target=/weights \
    name="${MODEL_NAME%.pt}" \
 && /opt/venv/bin/python -m application.export "$name" --out /weights \
 && install -D "/weights/$name.onnx" "/models/$name.onnx"

# ----------------------------------------------------------------- build ---
FROM base AS build
# "cpu" (default) or "gpu" (NVIDIA, CUDA libraries from pip wheels)
ARG RUNTIME=cpu
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-default-groups --no-install-project --extra ${RUNTIME}
COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-editable --extra ${RUNTIME}

# --------------------------------------------------------------- runtime ---
FROM ${PYTHON_IMAGE} AS runtime
ARG MODEL_NAME=yolo26n

RUN useradd --system --uid 10001 --no-create-home app

COPY --from=build /opt/venv /opt/venv
# The model is part of the image: no download at startup, works offline.
COPY --from=export --chown=app:app /models /models

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MODELS_DIR=/models \
    MODEL_NAME=${MODEL_NAME}

USER app
EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=4)"]

CMD ["server"]
