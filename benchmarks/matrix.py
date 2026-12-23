"""Run the experiment matrix of docs/evaluation.md and aggregate the results.

Launches the workers once, then for every repetition and policy (order rotated between
repetitions) restarts the manager, waits for re-registration, runs an untimed warm-up and
one `benchmarks.benchmark` run per camera count. Optionally runs a fault-injection
experiment (stop one worker during a run, restart it later).

Examples:

    # Real YOLO on a CPU worker and a GPU worker of the same machine
    python -m benchmarks.matrix --name yolo --image bus.jpg --model yolo11n.pt \\
        --worker cpu=cpu --worker gpu=0 --cameras 1 2 4 8 --repeats 3 --duration 30 \\
        --policies static:cpu static:gpu round_robin resource_aware

    # Orchestration only: N simulated workers
    python -m benchmarks.matrix --name sim --synthetic --simulated 4 --simulated-delay-ms 100

Outputs go to benchmarks/results/<name>/ (raw run folders, matrix.csv, fault.json).
"""

import argparse
import asyncio
import csv
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

from benchmarks.benchmark import run as run_benchmark

ROOT = Path(__file__).resolve().parent.parent


def parse_cpus(spec: str) -> list[int]:
    """`0-3,8` -> [0, 1, 2, 3, 8]"""
    cpus = []
    for part in spec.split(","):
        low, _, high = part.partition("-")
        cpus.extend(range(int(low), int(high or low) + 1))
    return cpus


class Cluster:
    def __init__(self, args, output: Path):
        self.args = args
        self.output = output
        self.manager_url = f"http://127.0.0.1:{args.port}"
        self.manager: subprocess.Popen | None = None
        self.workers: dict[str, tuple[list[str], subprocess.Popen]] = {}
        self.pinning: dict[str, str] = {}
        self.logs = []

    def _spawn(self, name: str, options: list[str], cpus: str | None = None) -> subprocess.Popen:
        """Start `python -m <options>`, optionally pinned to a CPU list (Linux `taskset`)."""
        log = (self.output / f"{name}.log").open("a", encoding="utf-8")
        self.logs.append(log)
        command = [sys.executable, "-m", *options]
        env = os.environ.copy()
        if cpus:
            command = ["taskset", "-c", cpus, *command]
            # One PyTorch/OpenMP thread per pinned CPU: no oversubscription.
            env["OMP_NUM_THREADS"] = str(len(parse_cpus(cpus)))
        return subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)

    @staticmethod
    def _stop(process: subprocess.Popen | None) -> None:
        if process and process.poll() is None:
            process.send_signal(signal.SIGINT if os.name != "nt" else signal.CTRL_BREAK_EVENT)
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def start_worker(self, worker_id: str) -> None:
        options = self.workers[worker_id][0]
        process = self._spawn(f"worker-{worker_id}", options, self.pinning.get(worker_id))
        self.workers[worker_id] = (options, process)

    def kill_worker(self, worker_id: str) -> None:
        """Simulated crash: no graceful shutdown, in-flight requests are lost."""
        process = self.workers[worker_id][1]
        process.kill()
        process.wait()

    def add_worker(
        self, worker_id: str, port: int, extra: list[str], cpus: str | None = None
    ) -> None:
        options = [
            "worker.main",
            "--worker-id", worker_id,
            "--port", str(port),
            "--manager", self.manager_url,
            "--heartbeat-interval", "1",
            *extra,
        ]  # fmt: skip
        self.workers[worker_id] = (options, None)
        if cpus:
            self.pinning[worker_id] = cpus
        self.start_worker(worker_id)

    def start_manager(self, policy: str) -> None:
        self._stop(self.manager)
        name, _, static = policy.partition(":")
        options = ["manager.main", "--port", str(self.args.port), "--scheduler", name]
        if static:
            options += ["--static-worker", static]
        cpus = self.args.manager_cpus
        self.manager = self._spawn(f"manager-{policy.replace(':', '-')}", options, cpus)

    def wait_online(self, expected: int, timeout: float = 180) -> list[dict]:
        until = time.monotonic() + timeout
        with httpx.Client(trust_env=False, timeout=2) as client:
            while time.monotonic() < until:
                try:
                    workers = client.get(f"{self.manager_url}/workers").json()["workers"]
                    online = [w for w in workers if w["online"]]
                    if len(online) >= expected:
                        return online
                except (httpx.HTTPError, KeyError, ValueError):
                    pass
                time.sleep(0.2)
        raise RuntimeError(f"Fewer than {expected} workers online; see logs in {self.output}")

    def close(self) -> None:
        self._stop(self.manager)
        for _, process in self.workers.values():
            self._stop(process)
        for log in self.logs:
            log.close()


def bench_args(args, cameras: int, duration: float, output: Path) -> argparse.Namespace:
    return argparse.Namespace(
        url=f"http://127.0.0.1:{args.port}",
        image=args.image,
        video=args.video,
        synthetic=args.synthetic,
        video_frames=120,
        model=args.model,
        cameras=cameras,
        fps=args.fps,
        duration=duration,
        deadline_ms=args.deadline_ms,
        output=output,
    )


def summary_row(name: str, policy: str, repeat: int, summary: dict) -> dict:
    completed = max(1, summary["completed"])
    statuses = summary["statuses"]
    row = {
        "experiment": name,
        "policy": policy,
        "cameras": summary["cameras"],
        "repeat": repeat,
        "offered_fps": summary["offered_fps"],
        "offered_frames": summary["offered_frames"],
        "completed": summary["completed"],
        "completion_ratio": round(summary["completion_ratio"], 4),
        "throughput_fps": round(summary["throughput_fps_including_drain"], 3),
        "mean_ms": summary["mean_request_ms"],
        "p50_ms": summary["p50_request_ms"],
        "p95_ms": summary["p95_request_ms"],
        "client_drop": statuses.get("client_drop", 0),
        "busy_429": statuses.get("429", 0),
        "unavailable_503": statuses.get("503", 0),
        "deadline_504": statuses.get("504", 0),
    }
    for worker, count in sorted(summary["per_worker"].items()):
        row[f"share_{worker}"] = round(count / completed, 4)
    return row


async def fault_run(cluster: Cluster, args, output: Path) -> dict:
    """Kill `args.fault_worker` at `fault_at` s, restart it at `restart_at` s."""
    events = {}

    async def inject():
        started = time.monotonic()
        await asyncio.sleep(args.fault_at)
        events["stopped_at_s"] = time.monotonic() - started
        await asyncio.to_thread(cluster.kill_worker, args.fault_worker)
        events["stop_returned_at_s"] = time.monotonic() - started
        await asyncio.sleep(max(0, args.restart_at - (time.monotonic() - started)))
        events["restarted_at_s"] = time.monotonic() - started
        cluster.start_worker(args.fault_worker)

    summary, _ = await asyncio.gather(
        run_benchmark(bench_args(args, args.fault_cameras, args.fault_duration, output)), inject()
    )
    return {
        "events": events,
        "summary": {k: v for k, v in summary.items() if k != "initial_workers"},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True)
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--image", type=Path)
    sources.add_argument("--video", type=Path)
    sources.add_argument("--synthetic", action="store_true")
    parser.add_argument("--model", help="Model string registered by the workers")
    parser.add_argument(
        "--worker",
        action="append",
        default=[],
        help="ID=DEVICE[@CPUS] YOLO worker, e.g. cpu=cpu@0-3",
    )
    parser.add_argument("--manager-cpus", help="Pin the manager to these CPUs (Linux)")
    parser.add_argument("--simulated", type=int, default=0, help="Number of simulated workers")
    parser.add_argument("--simulated-delay-ms", type=float, default=100)
    parser.add_argument("--worker-arg", action="append", default=[], help="Extra worker option")
    parser.add_argument("--policies", nargs="+", default=["round_robin", "resource_aware"])
    parser.add_argument("--cameras", nargs="+", type=int, default=[1, 2, 4, 8])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--duration", type=float, default=30)
    parser.add_argument("--warmup", type=float, default=5)
    parser.add_argument("--fps", type=float, default=5)
    parser.add_argument("--deadline-ms", type=int, default=2000)
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--fault-worker", help="Worker to stop during the fault experiment")
    parser.add_argument("--fault-policy", default="resource_aware")
    parser.add_argument("--fault-cameras", type=int, default=2)
    parser.add_argument("--fault-duration", type=float, default=40)
    parser.add_argument("--fault-at", type=float, default=12)
    parser.add_argument("--restart-at", type=float, default=24)
    parser.add_argument("--skip-matrix", action="store_true")
    args = parser.parse_args()

    output = (ROOT / "benchmarks" / "results" / args.name).resolve()
    output.mkdir(parents=True, exist_ok=True)
    cluster = Cluster(args, output)
    rows = []
    try:
        cluster.start_manager(args.policies[0])
        port = args.port + 1
        for spec in args.worker:
            worker_id, _, rest = spec.partition("=")
            device, _, cpus = rest.partition("@")
            extra = ["--backend", "yolo", "--model", args.model, "--device", device or "cpu"]
            cluster.add_worker(worker_id, port, [*extra, *args.worker_arg], cpus or None)
            port += 1
        for i in range(args.simulated):
            extra = ["--backend", "simulated", "--simulated-delay-ms", str(args.simulated_delay_ms)]
            cluster.add_worker(f"sim{i + 1}", port, [*extra, *args.worker_arg])
            port += 1
        expected = len(cluster.workers)
        cluster.wait_online(expected)

        for repeat in range(1, (0 if args.skip_matrix else args.repeats) + 1):
            shift = (repeat - 1) % len(args.policies)
            for policy in args.policies[shift:] + args.policies[:shift]:
                cluster.start_manager(policy)
                cluster.wait_online(expected)
                warm = output / "_warmup"
                asyncio.run(run_benchmark(bench_args(args, max(args.cameras), args.warmup, warm)))
                for cameras in args.cameras:
                    folder = output / policy.replace(":", "-") / f"c{cameras}" / f"r{repeat}"
                    summary = asyncio.run(
                        run_benchmark(bench_args(args, cameras, args.duration, folder))
                    )
                    row = summary_row(args.name, policy, repeat, summary)
                    rows.append(row)
                    print(json.dumps(row), flush=True)

        if rows:
            # Worker-share columns differ between policies: union of all keys.
            fields = list(rows[0]) + sorted({k for row in rows for k in row} - set(rows[0]))
            with (output / "matrix.csv").open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(rows)

        if args.fault_worker:
            cluster.start_manager(args.fault_policy)
            cluster.wait_online(expected)
            warm = bench_args(args, args.fault_cameras, args.warmup, output / "_warmup")
            asyncio.run(run_benchmark(warm))
            report = asyncio.run(fault_run(cluster, args, output / "fault"))
            (output / "fault.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(json.dumps(report["events"]), flush=True)
    finally:
        cluster.close()


if __name__ == "__main__":
    main()
