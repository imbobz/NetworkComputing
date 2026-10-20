from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables (or a local `.env`)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8080
    log_level: str = "info"

    # `<models_dir>/<model_name>.onnx` is loaded. If it is missing and the export tools are
    # installed (`uv sync --group export`), it is exported from `<model_name>.pt` first.
    model_name: str = "yolo26n"
    models_dir: Path = Path("models")
    # "cpu", "cuda" or "tensorrt". Empty = the fastest one available.
    device: str = ""
    # CPU threads per inference (0 = ONNX Runtime default: all physical cores).
    threads: int = Field(0, ge=0)

    confidence: float = Field(0.25, ge=0, le=1)
    image_size: int = Field(640, ge=32)

    # Dynamic batching: frames arriving together share one model run.
    max_batch: int = Field(8, ge=1)
    batch_wait_ms: float = Field(2, ge=0)

    # Limits (untrusted input).
    max_image_mb: float = Field(10, gt=0)
    max_image_pixels: int = Field(40_000_000, gt=0)
    max_streams: int = Field(32, ge=1)
    stream_idle_timeout: float = Field(60, gt=0)
    # Frames a stream may have in flight (lets clients overlap network and inference).
    stream_pipeline: int = Field(2, ge=1, le=8)

    @field_validator("model_name")
    @classmethod
    def _strip_extension(cls, name: str) -> str:
        return name.removesuffix(".pt").removesuffix(".onnx")

    @property
    def max_image_bytes(self) -> int:
        return int(self.max_image_mb * 1024 * 1024)

    @property
    def model_path(self) -> Path:
        return self.models_dir / f"{self.model_name}.onnx"


@lru_cache
def get_settings() -> Settings:
    return Settings()
