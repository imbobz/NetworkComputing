"""Does a busy co-located worker slow another one down? (experimental control, Linux)

    python -m benchmarks.interference --image frame.jpg --model yolo11n.pt \\
        --target gpu=0@1-4 --other cpu=cpu@12-15 --manager-cpus 6-7 --cameras 8 --fps 10

Starts both workers and a manager with the static policy on the target worker, then alternates
runs where the other worker is idle and runs where it is kept busy by direct requests to its
/infer endpoint (bypassing the manager). The target's throughput and slot time are compared.
Results: benchmarks/results/<name>/interference.json.
"""

import argparse
import asyncio
import json
import statistics
import threading
from pathlib import Path

import httpx

from benchmarks.benchmark import run as run_benchmark
from benchmarks.matrix import ROOT, Cluster, bench_args


def keep_busy(url: str, data: bytes, stop: threading.Event, counter: list[int]) -> None:
    with httpx.Client(trust_env=False, timeout=10) as client:
        while not stop.is_set():
            response = client.post(f"{url}/infer", files={"image": ("f.jpg", data)})
            if response.is_success:
                counter[0] += 1


def slot_ms(folder: Path) -> float | None:
    import csv

    values = []
    for path in folder.rglob("requests.csv"):
        with path.open() as handle:
            values += [float(r["dispatch_time_ms"]) for r in csv.DictReader(handle)
                       if r["status"] == "200"]  # fmt: skip
    return statistics.median(values) if values else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", default="interference")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--target", required=True, help="ID=DEVICE[@CPUS] measured worker")
    parser.add_argument("--other", required=True, help="ID=DEVICE[@CPUS] co-located worker")
    parser.add_argument("--manager-cpus")
    parser.add_argument("--cameras", type=int, default=8)
    parser.add_argument("--fps", type=float, default=10)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--port", type=int, default=8800)
    args = parser.parse_args()
    args.video = None
    args.synthetic = False
    args.deadline_ms = 2000

    output = ROOT / "benchmarks" / "results" / args.name
    output.mkdir(parents=True, exist_ok=True)
    cluster = Cluster(args, output)
    data = args.image.read_bytes()
    results = {"idle": [], "busy": []}
    try:
        target_id = args.target.partition("=")[0]
        cluster.start_manager(f"static:{target_id}")
        urls = {}
        for port, spec in enumerate((args.target, args.other), args.port + 1):
            worker_id, _, rest = spec.partition("=")
            device, _, cpus = rest.partition("@")
            extra = ["--backend", "yolo", "--model", args.model, "--device", device]
            cluster.add_worker(worker_id, port, extra, cpus or None)
            urls[worker_id] = f"http://127.0.0.1:{port}"
        cluster.wait_online(2)
        other_url = urls[args.other.partition("=")[0]]
        warm = bench_args(args, args.cameras, 5, output / "_warmup")
        asyncio.run(run_benchmark(warm))
        for repeat in range(1, args.repeats + 1):
            for condition in ("idle", "busy"):
                stop, counter = threading.Event(), [0]
                thread = None
                if condition == "busy":
                    thread = threading.Thread(
                        target=keep_busy, args=(other_url, data, stop, counter)
                    )
                    thread.start()
                folder = output / condition / f"r{repeat}"
                summary = asyncio.run(
                    run_benchmark(bench_args(args, args.cameras, args.duration, folder))
                )
                stop.set()
                if thread:
                    thread.join()
                entry = {
                    "throughput_fps": summary["throughput_fps_including_drain"],
                    "completion_ratio": summary["completion_ratio"],
                    "p95_ms": summary["p95_request_ms"],
                    "slot_ms": slot_ms(folder),
                    "other_fps": counter[0] / args.duration,
                }
                results[condition].append(entry)
                print(condition, json.dumps(entry), flush=True)
    finally:
        cluster.close()
    report = {
        condition: {
            key: statistics.fmean(e[key] for e in entries)
            for key in entries[0]
            if all(e[key] is not None for e in entries)
        }
        | {"runs": entries}
        for condition, entries in results.items()
        if entries
    }
    (output / "interference.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({c: {k: v for k, v in r.items() if k != "runs"} for c, r in report.items()}))


if __name__ == "__main__":
    main()
