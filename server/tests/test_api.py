import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from .conftest import encode


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_model_info(client: TestClient) -> None:
    info = client.get("/api/model").json()
    assert info["labels"] == ["cat"]
    assert info["url"] == "/api/model/file?v=abc123"


def test_model_file_is_cached_forever_only_when_versioned(client: TestClient) -> None:
    versioned = client.get("/api/model/file?v=abc123")
    assert versioned.content == b"onnx"
    assert "immutable" in versioned.headers["cache-control"]
    assert client.get("/api/model/file").headers["cache-control"] == "no-cache"


def test_detect(client: TestClient, jpeg: bytes) -> None:
    response = client.post("/api/detect", files={"image": ("frame.jpg", jpeg, "image/jpeg")})
    assert response.status_code == 200
    body = response.json()
    assert (body["width"], body["height"]) == (64, 48)
    assert body["detections"][0]["label"] == "cat"


def test_detect_rejects_non_image(client: TestClient) -> None:
    response = client.post("/api/detect", files={"image": ("a.txt", b"hello", "text/plain")})
    assert response.status_code == 422


def test_detect_rejects_big_file(client: TestClient) -> None:
    big = b"0" * (60 * 1024)  # limit is 0.05 MB in the test config
    response = client.post("/api/detect", files={"image": ("big.jpg", big, "image/jpeg")})
    assert response.status_code == 413


def test_detect_rejects_too_many_pixels(client: TestClient) -> None:
    # Small file (solid colour compresses well) but 4 Mpx > 1 Mpx limit.
    image = encode(2000, 2000, "PNG")
    assert len(image) < 50 * 1024
    response = client.post("/api/detect", files={"image": ("huge.png", image, "image/png")})
    assert response.status_code == 413


def test_detect_requires_file(client: TestClient) -> None:
    assert client.post("/api/detect").status_code == 422


def test_stream(client: TestClient, jpeg: bytes) -> None:
    with client.websocket_connect("/api/ws") as ws:
        ws.send_bytes(jpeg)
        assert ws.receive_json()["width"] == 64

        ws.send_bytes(b"not an image")
        assert "error" in ws.receive_json()

        ws.send_text("hello")
        assert "error" in ws.receive_json()

        ws.send_bytes(jpeg)  # the stream survives errors
        assert ws.receive_json()["detections"]


def test_stream_pipelines_frames_in_order(client: TestClient) -> None:
    sizes = [(64, 48), (32, 32), (80, 20)]
    with client.websocket_connect("/api/ws") as ws:
        for width, height in sizes:
            ws.send_bytes(encode(width, height))
        received = [ws.receive_json() for _ in sizes]
    assert [(r["width"], r["height"]) for r in received] == sizes


def test_stream_limit(client: TestClient) -> None:
    with client.websocket_connect("/api/ws"), client.websocket_connect("/api/ws"):
        with (
            pytest.raises(WebSocketDisconnect) as refused,
            client.websocket_connect("/api/ws") as ws,
        ):
            ws.receive_json()
        assert refused.value.code == 1013
    with client.websocket_connect("/api/ws") as ws:  # slots are released
        ws.send_bytes(encode(8, 8))
        assert ws.receive_json()["width"] == 8


def test_stream_idle_timeout(client: TestClient) -> None:
    with client.websocket_connect("/api/ws") as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()  # nothing sent: closed after 0.5 s
    assert closed.value.code == 1000


def test_metrics(client: TestClient, jpeg: bytes) -> None:
    client.get("/api/health")
    body = client.get("/metrics").text
    assert 'http_requests_total{method="GET",route="/api/health",status="200"}' in body
    assert "ws_connections" in body
