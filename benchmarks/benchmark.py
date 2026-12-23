"""Fixed-rate replay with one outstanding frame per camera and explicit drop accounting."""

import argparse
import asyncio
import csv
import io
import json
import time
from collections import Counter
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

from manager.monitoring import percentile


def load_frames(args) -> list[bytes]:
    if args.image:
        return [args.image.read_bytes()]
    if args.video:
        try:
            import cv2
        except ImportError as exc:
            raise RuntimeError('Video replay requires pip install -e ".[camera]"') from exc
        cap = cv2.VideoCapture(str(args.video))
        frames = []
        try:
            while len(frames) < args.video_frames:
                success, frame = cap.read()
                if not success:
                    break
                height, width = frame.shape[:2]
                frame = cv2.resize(frame, (640, round(height * 640 / width)))
                encoded, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if encoded:
                    frames.append(jpeg.tobytes())
        finally:
            cap.release()
        if not frames:
            raise ValueError("No readable frames in video")
        return frames
    image = Image.new("RGB", (640, 360), "#152b39")
    ImageDraw.Draw(image).text((24, 24), "SIMULATED BENCHMARK - NOT OBJECT DETECTION", fill="white")
    output = io.BytesIO()
    image.save(output, format="JPEG")
    return [output.getvalue()]


async def run(args) -> dict:
    frames = load_frames(args)
    base_url = args.url.rstrip("/")
    rows = []
    resource_samples = []
    async with httpx.AsyncClient(trust_env=False, timeout=args.deadline_ms / 1000 + 1) as client:
        health = await client.get(f"{base_url}/health")
        health.raise_for_status()
        worker_response = await client.get(f"{base_url}/workers")
        worker_response.raise_for_status()
        initial_workers = worker_response.json()["workers"]
        eligible = [
            w
            for w in initial_workers
            if w["online"] and (args.model is None or w["model"] == args.model)
        ]
        if not eligible:
            raise ValueError("No online workers matching this experiment")
        backends = {w["backend"] for w in eligible}
        if args.synthetic and backends != {"simulated"}:
            raise ValueError(
                "--synthetic requires exclusively simulated workers; set --model simulated"
            )
        if len(backends) != 1:
            raise ValueError("Do not mix simulated and YOLO workers in one experiment; set --model")
        started = time.monotonic()
        started_wall = time.time()

        async def request(camera: int, frame_id: int):
            before = time.monotonic()
            row = {
                "camera_id": f"bench_{camera:02d}",
                "frame_id": frame_id,
                "offset_seconds": before - started,
            }
            fields = {
                "camera_id": row["camera_id"],
                "frame_id": str(frame_id),
                "deadline_ms": str(args.deadline_ms),
            }
            if args.model:
                fields["model"] = args.model
            try:
                response = await client.post(
                    f"{base_url}/detect",
                    data=fields,
                    files={"image": ("frame.jpg", frames[frame_id % len(frames)], "image/jpeg")},
                )
                row["status"] = str(response.status_code)
                if response.is_success:
                    result = response.json()
                    for key in (
                        "worker_id",
                        "backend",
                        "model",
                        "inference_time_ms",
                        "worker_time_ms",
                        "manager_time_ms",
                        "dispatch_time_ms",
                        "transport_overhead_ms",
                        "attempts",
                    ):
                        row[key] = result[key]
            except httpx.HTTPError as exc:
                row["status"] = "transport_error"
                row["error"] = type(exc).__name__
            row["request_latency_ms"] = (time.monotonic() - before) * 1000
            rows.append(row)

        async def camera_loop(camera: int):
            pending = None
            # Offset sources evenly to avoid a coincidental synchronized burst.
            frame_id = 0
            while True:
                target = started + camera / args.cameras / args.fps + frame_id / args.fps
                if target >= started + args.duration:
                    break
                await asyncio.sleep(max(0, target - time.monotonic()))
                if pending and not pending.done():
                    rows.append(
                        {
                            "camera_id": f"bench_{camera:02d}",
                            "frame_id": frame_id,
                            "offset_seconds": time.monotonic() - started,
                            "status": "client_drop",
                        }
                    )
                else:
                    if pending:
                        await pending
                    pending = asyncio.create_task(request(camera, frame_id))
                frame_id += 1
            if pending:
                await pending

        async def sample_resources():
            while time.monotonic() - started < args.duration:
                try:
                    response = await client.get(f"{base_url}/workers", timeout=2)
                    response.raise_for_status()
                    resource_samples.append(
                        {
                            "offset_seconds": time.monotonic() - started,
                            "workers": response.json()["workers"],
                        }
                    )
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1)

        await asyncio.gather(
            *(camera_loop(camera) for camera in range(args.cameras)), sample_resources()
        )
        elapsed = time.monotonic() - started
        statuses = Counter(row["status"] for row in rows)
        successful = [row for row in rows if row["status"] == "200"]
        latencies = [row["request_latency_ms"] for row in successful]
        summary = {
            "scheduler": health.json()["scheduler"],
            "backend": next(iter(backends)),
            "model_filter": args.model,
            "source": str(args.image or args.video or "synthetic"),
            "started_at_unix": started_wall,
            "duration_seconds": args.duration,
            "elapsed_including_drain_seconds": elapsed,
            "cameras": args.cameras,
            "fps_per_camera": args.fps,
            "offered_fps": args.fps * args.cameras,
            "deadline_ms": args.deadline_ms,
            "offered_frames": len(rows),
            "statuses": dict(statuses),
            "completed": len(successful),
            "completion_ratio": len(successful) / len(rows) if rows else 0,
            "throughput_fps_including_drain": len(successful) / elapsed,
            "mean_request_ms": sum(latencies) / len(latencies) if latencies else None,
            "p50_request_ms": percentile(latencies, 0.5),
            "p95_request_ms": percentile(latencies, 0.95),
            "per_worker": dict(Counter(row["worker_id"] for row in successful)),
            "initial_workers": initial_workers,
        }
    args.output.mkdir(parents=True, exist_ok=True)
    fields = [
        "camera_id",
        "frame_id",
        "offset_seconds",
        "status",
        "request_latency_ms",
        "worker_id",
        "backend",
        "model",
        "inference_time_ms",
        "worker_time_ms",
        "manager_time_ms",
        "dispatch_time_ms",
        "transport_overhead_ms",
        "attempts",
        "error",
    ]
    with (args.output / "requests.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: row["offset_seconds"]))
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (args.output / "resources.json").write_text(
        json.dumps(resource_samples, indent=2), encoding="utf-8"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("--image", type=Path)
    sources.add_argument("--video", type=Path)
    sources.add_argument("--synthetic", action="store_true", help="Network simulation only")
    parser.add_argument("--video-frames", type=int, default=120)
    parser.add_argument("--model")
    parser.add_argument("--cameras", type=int, default=4)
    parser.add_argument("--fps", type=float, default=5)
    parser.add_argument("--duration", type=float, default=20)
    parser.add_argument("--deadline-ms", type=int, default=2000)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/results/run"))
    args = parser.parse_args()
    if (
        args.cameras <= 0
        or args.fps <= 0
        or args.duration <= 0
        or args.video_frames <= 0
        or not 50 <= args.deadline_ms <= 60000
    ):
        parser.error("Counts, rates, and duration must be positive; deadline must be 50–60000 ms")
    print(json.dumps(asyncio.run(run(args)), indent=2))


if __name__ == "__main__":
    main()
