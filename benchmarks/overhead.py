"""Cost of the manager hop: the same image sent directly to a worker and through the manager.

    python -m benchmarks.overhead --image frame.jpg --worker http://127.0.0.1:8802 \\
        --manager http://127.0.0.1:8800 --model yolo11n.pt --requests 300 --output overhead.json

Requests are sequential (one in flight), alternating direct and relayed, so both paths see the
same worker state. Reports median and P95 client latency, and the median of each stage.

Direct requests are invisible to the manager: a heartbeat sampled while one runs reports the
worker busy until the next heartbeat, and the manager answers 429. Such relayed requests are
retried after a short pause; the retries are counted and excluded from the latencies.
"""

import argparse
import json
import statistics
import time
from pathlib import Path

import httpx

from manager.monitoring import percentile


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--worker", required=True, help="Worker base URL")
    parser.add_argument("--manager", required=True, help="Manager base URL")
    parser.add_argument("--worker-id", help="Pin relayed requests to this worker (static policy)")
    parser.add_argument("--model")
    parser.add_argument("--requests", type=int, default=300)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = args.image.read_bytes()
    samples: dict[str, list[dict]] = {"direct": [], "manager": []}
    busy_retries = 0

    with httpx.Client(trust_env=False, timeout=10) as client:
        for i in range(args.requests + 10):
            for path in ("direct", "manager"):
                url = f"{args.worker}/infer" if path == "direct" else f"{args.manager}/detect"
                fields = {"camera_id": "overhead", "frame_id": str(i)}
                if path == "manager" and args.model:
                    fields["model"] = args.model
                for _ in range(100):
                    started = time.perf_counter()
                    response = client.post(url, files={"image": ("f.jpg", data)}, data=fields)
                    elapsed = (time.perf_counter() - started) * 1000
                    if response.status_code != 429:
                        break
                    busy_retries += 1
                    time.sleep(0.1)
                response.raise_for_status()
                if i >= 10:  # warm-up
                    samples[path].append({"client_ms": elapsed, **response.json()})

    report = {"image_bytes": len(data), "requests": args.requests, "busy_retries": busy_retries}
    for path, rows in samples.items():
        latencies = [r["client_ms"] for r in rows]
        entry = {
            "median_ms": statistics.median(latencies),
            "p95_ms": percentile(latencies, 0.95),
            "inference_ms": statistics.median(r["inference_time_ms"] for r in rows),
            "worker_ms": statistics.median(r["worker_time_ms"] for r in rows),
            "workers": sorted({r["worker_id"] for r in rows}),
        }
        if path == "manager":
            entry["dispatch_ms"] = statistics.median(r["dispatch_time_ms"] for r in rows)
            entry["manager_ms"] = statistics.median(r["manager_time_ms"] for r in rows)
        report[path] = entry
    report["added_median_ms"] = report["manager"]["median_ms"] - report["direct"]["median_ms"]
    print(json.dumps(report, indent=2))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
