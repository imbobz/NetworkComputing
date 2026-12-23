"""Launch an isolated simulated cluster, compare policies, and verify live failover.

This is a functional smoke check, not a research performance evaluation.
"""

import argparse
import asyncio
import io
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from PIL import Image

from benchmarks.benchmark import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8800, help="Uses this port and the next two")
    parser.add_argument(
        "--output", type=Path, default=Path("benchmarks/results/verification/cluster")
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    for port in range(args.port, args.port + 3):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    processes = []
    handles = []
    manager_url = f"http://127.0.0.1:{args.port}"

    def start(name, module, options):
        log = (output / f"{name}.log").open("w", encoding="utf-8")
        handles.append(log)
        process = subprocess.Popen(
            [sys.executable, "-m", module, *options],
            cwd=root,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        processes.append(process)
        return process

    def stop(process):
        if process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        else:
            process.terminate()
        process.wait(timeout=10)

    def wait_for_workers(client, expected):
        until = time.monotonic() + 15
        while time.monotonic() < until:
            try:
                response = client.get(f"{manager_url}/workers")
                if response.is_success:
                    online = [w for w in response.json()["workers"] if w["online"]]
                    if len(online) == expected:
                        return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        raise RuntimeError(f"Expected {expected} online workers; inspect {output}")

    image = io.BytesIO()
    Image.new("RGB", (160, 120), "navy").save(image, "JPEG")
    report = {}
    try:
        with httpx.Client(trust_env=False, timeout=12) as client:
            manager = start(
                "manager-round-robin",
                "manager.main",
                ["--port", str(args.port), "--scheduler", "round_robin"],
            )
            worker_options = [
                "--manager",
                manager_url,
                "--backend",
                "simulated",
                "--heartbeat-interval",
                "0.3",
            ]
            fast = start(
                "worker-fast",
                "worker.main",
                [
                    *worker_options,
                    "--worker-id",
                    "a",
                    "--port",
                    str(args.port + 1),
                    "--simulated-delay-ms",
                    "40",
                ],
            )
            start(
                "worker-slow",
                "worker.main",
                [
                    *worker_options,
                    "--worker-id",
                    "b",
                    "--port",
                    str(args.port + 2),
                    "--simulated-delay-ms",
                    "180",
                ],
            )
            wait_for_workers(client, 2)

            def detect(frame_id):
                response = client.post(
                    f"{manager_url}/detect",
                    files={"image": ("frame.jpg", image.getvalue(), "image/jpeg")},
                    data={
                        "camera_id": "smoke",
                        "frame_id": str(frame_id),
                        "model": "simulated",
                        "deadline_ms": "10000",
                    },
                )
                response.raise_for_status()
                return response.json()

            baseline = [detect(i)["worker_id"] for i in range(4)]
            assert baseline == ["a", "b", "a", "b"], baseline
            report["round_robin_sequence"] = baseline
            for policy in ("round_robin", "resource_aware", "static"):
                if policy != "round_robin":
                    stop(manager)
                    options = ["--port", str(args.port), "--scheduler", policy]
                    if policy == "static":
                        options += ["--static-worker", "a"]
                    manager = start(f"manager-{policy}", "manager.main", options)
                    wait_for_workers(client, 2)
                summary = asyncio.run(
                    run(
                        argparse.Namespace(
                            image=None,
                            video=None,
                            synthetic=True,
                            model="simulated",
                            url=manager_url,
                            deadline_ms=2000,
                            cameras=2,
                            fps=2,
                            duration=3,
                            output=output / policy,
                        )
                    )
                )
                assert summary["completed"] > 0, summary
                report[policy] = {
                    key: summary[key]
                    for key in ("completed", "offered_frames", "mean_request_ms", "per_worker")
                }
                print(f"{policy}: {summary['completed']}/{summary['offered_frames']} frames")
                if policy == "resource_aware":
                    assert detect(100)["worker_id"] == "a"
                    stop(fast)
                    recovered = detect(101)
                    assert recovered["worker_id"] == "b", recovered
                    assert recovered["attempts"] == 2, recovered
                    report["live_failover"] = {
                        "worker_id": recovered["worker_id"],
                        "attempts": recovered["attempts"],
                    }
                    fast = start(
                        "worker-fast-rejoined",
                        "worker.main",
                        [
                            *worker_options,
                            "--worker-id",
                            "a",
                            "--port",
                            str(args.port + 1),
                            "--simulated-delay-ms",
                            "40",
                        ],
                    )
                    wait_for_workers(client, 2)
            report["status"] = "passed"
            (output / "smoke-report.json").write_text(
                json.dumps(report, indent=2), encoding="utf-8"
            )
            print(json.dumps(report, indent=2))
    finally:
        for process in reversed(processes):
            stop(process)
        for handle in handles:
            handle.close()


if __name__ == "__main__":
    main()
