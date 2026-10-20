from pydantic import BaseModel, Field


class Box(BaseModel):
    """Bounding box, normalised to [0, 1] relative to the image size."""

    x1: float
    y1: float
    x2: float
    y2: float


class Detection(BaseModel):
    label: str
    class_id: int
    confidence: float = Field(ge=0, le=1)
    box: Box


class DetectionResult(BaseModel):
    width: int
    height: int
    # Time spent on the server for this image: decoding + queueing + model.
    inference_ms: float
    detections: list[Detection]


class ModelInfo(BaseModel):
    name: str
    device: str
    labels: list[str]
    input_size: int
    # Short content hash: changes whenever the model file changes (cache busting).
    version: str
    size_bytes: int
    # ONNX file, for running the same model in the browser.
    url: str


class Health(BaseModel):
    status: str = "ok"


class ErrorMessage(BaseModel):
    error: str
