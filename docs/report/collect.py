"""Aggregate raw benchmark outputs (benchmarks/results, not versioned) into docs/report/data.

    python docs/report/collect.py

The report is then built from docs/report/data only, so it can be regenerated without
re-running the experiments.
"""

import csv
import json
import shutil
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "benchmarks" / "results"
DATA = Path(__file__).resolve().parent / "data"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def num(value):
    return float(value) if value not in (None, "") else None


def aggregate(rows: list[dict], keys=("policy", "cameras")) -> list[dict]:
    """Mean and standard deviation across repetitions of each condition."""
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        groups.setdefault(tuple(row[k] for k in keys), []).append(row)
    out = []
    metrics = ["throughput_fps", "completion_ratio", "mean_ms", "p50_ms", "p95_ms",
               "client_drop", "busy_429", "deadline_504", "offered_frames", "completed"]  # fmt: skip
    for key, group in groups.items():
        entry = dict(zip(keys, key, strict=True))
        entry["repeats"] = len(group)
        entry["offered_fps"] = num(group[0]["offered_fps"])
        for metric in metrics + sorted(k for k in group[0] if k.startswith("share_")):
            values = [num(r.get(metric)) or 0.0 for r in group]
            entry[metric] = statistics.fmean(values)
            entry[metric + "_sd"] = statistics.stdev(values) if len(values) > 1 else 0.0
        out.append(entry)
    return out


def stage_breakdown(folder: Path) -> dict:
    """Median latency components of successful requests, per worker."""
    per_worker: dict[str, dict[str, list[float]]] = {}
    for path in folder.rglob("requests.csv"):
        for row in read_csv(path):
            if row["status"] != "200":
                continue
            stages = per_worker.setdefault(row["worker_id"], {})
            for field in ("inference_time_ms", "worker_time_ms", "dispatch_time_ms",
                          "manager_time_ms", "request_latency_ms"):  # fmt: skip
                stages.setdefault(field, []).append(float(row[field]))
    return {
        worker: {field: statistics.median(values) for field, values in stages.items()}
        | {"n": len(stages["request_latency_ms"])}
        for worker, stages in per_worker.items()
    }


def slot_runs(folder: Path, cameras: int = 8, worker: str = "gpu") -> list[dict]:
    """Per run at `cameras` streams: the worker's median slot time and its completed frames/s.

    The slot time is the manager's dispatch time (the worker's slot is reserved meanwhile).
    """
    out = []
    for path in sorted(folder.glob(f"*/c{cameras}/r*/requests.csv")):
        rows = [r for r in read_csv(path) if r["status"] == "200" and r["worker_id"] == worker]
        summary = json.loads((path.parent / "summary.json").read_text())
        if rows:
            out.append({
                "policy": path.parents[2].name.replace("static-", "static:"),
                "repeat": int(path.parent.name.removeprefix("r")),
                "slot_ms": statistics.median(float(r["dispatch_time_ms"]) for r in rows),
                "worker_fps": len(rows) / summary["elapsed_including_drain_seconds"],
                "total_fps": summary["throughput_fps_including_drain"],
            })  # fmt: skip
    return out


def main():
    DATA.mkdir(exist_ok=True)

    hetero = RESULTS / "yolo11n-hetero"
    if (hetero / "matrix.csv").exists():
        rows = read_csv(hetero / "matrix.csv")
        shutil.copy(hetero / "matrix.csv", DATA / "hetero_runs.csv")
        (DATA / "hetero_summary.json").write_text(json.dumps(aggregate(rows), indent=1))
        (DATA / "hetero_slots.json").write_text(json.dumps(slot_runs(hetero), indent=1))
        (DATA / "hetero_stages.json").write_text(
            json.dumps(stage_breakdown(hetero / "round_robin"), indent=1)
        )
    if (hetero / "fault.json").exists():
        shutil.copy(hetero / "fault.json", DATA / "fault.json")
        shutil.copy(hetero / "fault" / "requests.csv", DATA / "fault_requests.csv")

    ablation = {}
    for variant in ("ablation-original", "ablation-final"):
        path = RESULTS / variant / "matrix.csv"
        if path.exists():
            ablation[variant.removeprefix("ablation-")] = aggregate(read_csv(path))
    runs = {}
    for variant in ("ablation-original", "ablation-final"):
        folder = RESULTS / variant / "resource_aware"
        entries = []
        for path in sorted(folder.glob("c*/r*/requests.csv")):
            ok = [r for r in read_csv(path) if r["status"] == "200"]
            summary = json.loads((path.parent / "summary.json").read_text())
            entries.append({
                "run": f"{path.parents[1].name}/{path.parent.name}",
                "slow_frames": sum(r["worker_id"] == "cpu" for r in ok),
                "p95_ms": summary["p95_request_ms"],
            })  # fmt: skip
        if entries:
            runs[variant.removeprefix("ablation-")] = entries
    if runs:
        (DATA / "ablation_runs.json").write_text(json.dumps(runs, indent=1))
    for variant in ("coldstart-original", "coldstart-final"):
        path = RESULTS / variant / "matrix.csv"
        if path.exists():
            ablation[variant.replace("-", "_")] = aggregate(read_csv(path))
    if ablation:
        (DATA / "ablation.json").write_text(json.dumps(ablation, indent=1))

    scaling = []
    for path in sorted(RESULTS.glob("sim-w*/matrix.csv")):
        workers = int(path.parent.name.removeprefix("sim-w"))
        for entry in aggregate(read_csv(path)):
            scaling.append({"workers": workers, **entry})
    if scaling:
        (DATA / "sim_scaling.json").write_text(json.dumps(scaling, indent=1))

    interference = RESULTS / "interference" / "interference.json"
    if interference.exists():
        shutil.copy(interference, DATA / "interference.json")

    overhead = RESULTS / "overhead.json"
    if overhead.exists():
        shutil.copy(overhead, DATA / "overhead.json")
    print("Wrote", sorted(p.name for p in DATA.iterdir()))


if __name__ == "__main__":
    main()
