import io

import pytest
from PIL import Image

from shared.schemas import WorkerRegistration


@pytest.fixture
def jpeg():
    output = io.BytesIO()
    Image.new("RGB", (160, 120), "navy").save(output, format="JPEG")
    return output.getvalue()


def registration(worker_id="a", delay=100, session="session-1", model="simulated"):
    return WorkerRegistration(
        worker_id=worker_id,
        session_id=session,
        base_url=f"http://{worker_id}:8001",
        model=model,
        backend="simulated",
        device="cpu",
        initial_inference_ms=delay,
    )
