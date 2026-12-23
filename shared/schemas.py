"""Wire contracts. All bounding boxes are xyxy pixels in the submitted image."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

SchedulerName = Literal["round_robin", "resource_aware", "static"]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class WorkerRegistration(WireModel):
    worker_id: str = Field(min_length=1, max_length=80, pattern=r"^[\w.-]+$")
    session_id: str = Field(min_length=1, max_length=80)
    base_url: HttpUrl
    model: str = Field(min_length=1, max_length=200)
    backend: Literal["yolo", "simulated"]
    device: str = Field(min_length=1, max_length=40)
    capacity: int = Field(default=1, ge=1, le=1)
    initial_inference_ms: float = Field(default=250, gt=0, le=60000)

    @field_validator("base_url")
    @classmethod
    def plain_origin(cls, value: HttpUrl) -> HttpUrl:
        if value.username or value.password or value.query or value.fragment:
            raise ValueError("base_url must not include credentials, query, or fragment")
        if value.path not in (None, "/"):
            raise ValueError("base_url must be a server origin without a path")
        return value


class Heartbeat(WireModel):
    worker_id: str
    session_id: str
    cpu_percent: float = Field(ge=0, le=100)
    memory_percent: float = Field(ge=0, le=100)
    gpu_percent: float | None = Field(default=None, ge=0, le=100)
    gpu_memory_percent: float | None = Field(default=None, ge=0, le=100)
    active_tasks: int = Field(ge=0, le=1)
    # Sequence number of the task running when this heartbeat was sampled. Lets the manager
    # discard a busy report that arrives after it has already received that task's result.
    active_task_seq: int | None = Field(default=None, ge=1)
    inference_ewma_ms: float | None = Field(default=None, gt=0)


class Detection(WireModel):
    label: str
    class_id: int = Field(ge=0)
    confidence: float = Field(ge=0, le=1)
    bbox: tuple[float, float, float, float]


class InferenceResult(WireModel):
    camera_id: str
    frame_id: int = Field(ge=0)
    worker_id: str
    model: str
    backend: Literal["yolo", "simulated"]
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    detections: list[Detection]
    inference_time_ms: float = Field(ge=0)
    worker_time_ms: float = Field(ge=0)
    # Per-session task sequence number on the worker (0 = not reported).
    task_seq: int = Field(default=0, ge=0)


class DetectionResult(InferenceResult):
    scheduler: SchedulerName
    attempts: int = Field(ge=1)
    manager_time_ms: float = Field(ge=0)
    dispatch_time_ms: float = Field(ge=0)
    transport_overhead_ms: float = Field(ge=0)
