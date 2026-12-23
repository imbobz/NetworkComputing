import time
from collections import Counter, deque

from shared.schemas import DetectionResult


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    low = int(index)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


class Metrics:
    def __init__(self):
        self.started = time.monotonic()
        self.counts: Counter = Counter()
        self.latencies: deque[float] = deque(maxlen=5000)
        self.completions: deque[float] = deque(maxlen=10000)
        self.recent: deque[dict] = deque(maxlen=30)
        self.per_worker: Counter = Counter()

    def success(self, result: DetectionResult) -> None:
        self.counts["completed"] += 1
        self.counts["successful_failovers"] += int(result.attempts > 1)
        self.per_worker[result.worker_id] += 1
        self.latencies.append(result.manager_time_ms)
        self.completions.append(time.monotonic())
        self.recent.appendleft({**result.model_dump(), "received_at": time.time()})

    def snapshot(self) -> dict:
        now = time.monotonic()
        while self.completions and self.completions[0] < now - 10:
            self.completions.popleft()
        latencies = list(self.latencies)
        return {
            "uptime_seconds": round(now - self.started, 2),
            "counts": dict(self.counts),
            "throughput_fps_10s": len(self.completions) / max(0.001, min(10, now - self.started)),
            "latency_window_size": len(latencies),
            "mean_manager_ms": sum(latencies) / len(latencies) if latencies else None,
            "p50_manager_ms": percentile(latencies, 0.5),
            "p95_manager_ms": percentile(latencies, 0.95),
            "per_worker": dict(self.per_worker),
            "recent": list(self.recent),
        }
