import argparse
import csv
import json

import httpx

from benchmarks import benchmark
from tests.conftest import registration
from tests.test_manager import worker_result


async def test_benchmark_preserves_offered_load_and_exports_failures(tmp_path, monkeypatch):
    real_client = httpx.AsyncClient

    async def dispatch(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"scheduler": "round_robin"})
        if request.url.path == "/workers":
            node = {**registration().model_dump(mode="json"), "online": True}
            return httpx.Response(200, json={"workers": [node]})
        result = worker_result(request, worker_id="a")
        if result["frame_id"] == 1:
            return httpx.Response(429, json={"detail": "busy"})
        return httpx.Response(
            200,
            json={
                **result,
                "attempts": 1,
                "manager_time_ms": 14,
                "dispatch_time_ms": 13,
                "transport_overhead_ms": 1,
            },
        )

    monkeypatch.setattr(
        benchmark.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(dispatch), **kwargs),
    )
    args = argparse.Namespace(
        image=None,
        video=None,
        synthetic=True,
        model="simulated",
        url="http://test",
        deadline_ms=1000,
        cameras=1,
        fps=10,
        duration=0.25,
        output=tmp_path,
    )
    summary = await benchmark.run(args)
    assert summary["offered_frames"] == 3
    assert summary["statuses"] == {"200": 2, "429": 1}
    assert summary["completion_ratio"] == 2 / 3
    assert summary["backend"] == "simulated"
    assert json.loads((tmp_path / "summary.json").read_text())["completed"] == 2
    with (tmp_path / "requests.csv").open() as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 3
    assert rows[1]["status"] == "429"
