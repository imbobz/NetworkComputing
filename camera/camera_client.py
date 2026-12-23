import argparse
import json
import time
from pathlib import Path

import httpx

from camera.capture import LatestCapture


def send_frame(client, url, data, camera_id, frame_id, deadline_ms, model, direct):
    fields = {"camera_id": camera_id, "frame_id": str(frame_id)}
    if not direct:
        fields["deadline_ms"] = str(deadline_ms)
        if model:
            fields["model"] = model
    return client.post(
        f"{url.rstrip('/')}/{'infer' if direct else 'detect'}",
        files={"image": ("frame.jpg", data, "image/jpeg")},
        data=fields,
        timeout=deadline_ms / 1000 + 0.5,
    )


def main():
    parser = argparse.ArgumentParser(description="Offload camera frames without loading YOLO")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--camera-id", default="camera_01")
    parser.add_argument("--source", default="0", help="Webcam index or video path")
    parser.add_argument(
        "--image", type=Path, help="Send a single image instead of opening a camera"
    )
    parser.add_argument("--model", help="Require a registered model, e.g. yolo11n.pt")
    parser.add_argument("--direct", action="store_true", help="Send to a worker's /infer endpoint")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--fps", type=float, default=10)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--jpeg-quality", type=int, default=80)
    parser.add_argument("--deadline-ms", type=int, default=2000)
    parser.add_argument("--duration", type=float, help="Stop after this many seconds")
    args = parser.parse_args()
    if (
        args.fps <= 0
        or args.width <= 0
        or not 1 <= args.jpeg_quality <= 100
        or not 50 <= args.deadline_ms <= 60000
        or (args.duration is not None and args.duration <= 0)
    ):
        parser.error("Invalid FPS, width, JPEG quality, deadline, or duration")
    with httpx.Client(trust_env=False) as client:
        if args.image:
            started = time.monotonic()
            response = send_frame(
                client,
                args.url,
                args.image.read_bytes(),
                args.camera_id,
                0,
                args.deadline_ms,
                args.model,
                args.direct,
            )
            response.raise_for_status()
            print(
                json.dumps(
                    {**response.json(), "client_request_ms": (time.monotonic() - started) * 1000},
                    indent=2,
                )
            )
            return

        try:
            import cv2
        except ImportError:
            parser.error('Camera capture requires: pip install -e ".[camera]"')
        capture = LatestCapture(args.source, args.width)
        last_id = -1
        dropped = 0
        started = next_send = time.monotonic()
        try:
            while args.duration is None or time.monotonic() - started < args.duration:
                time.sleep(max(0, next_send - time.monotonic()))
                frame = capture.next(last_id)
                if frame is None:
                    if capture.done:
                        break
                    continue
                dropped += max(0, frame.frame_id - last_id - 1)
                last_id = frame.frame_id
                remaining = args.deadline_ms - (time.monotonic() - frame.captured_at) * 1000
                if remaining < 50:
                    dropped += 1
                    continue
                success, jpeg = cv2.imencode(
                    ".jpg", frame.image, [cv2.IMWRITE_JPEG_QUALITY, args.jpeg_quality]
                )
                if not success:
                    continue
                next_send = time.monotonic() + 1 / args.fps
                try:
                    response = send_frame(
                        client,
                        args.url,
                        jpeg.tobytes(),
                        args.camera_id,
                        frame.frame_id,
                        int(remaining),
                        args.model,
                        args.direct,
                    )
                    if response.status_code in (429, 503, 504):
                        dropped += 1
                        print(
                            json.dumps(
                                {
                                    "frame_id": frame.frame_id,
                                    "status": response.status_code,
                                    "dropped_frames": dropped,
                                }
                            )
                        )
                        continue
                    response.raise_for_status()
                    result = response.json()
                except httpx.HTTPError as exc:
                    dropped += 1
                    print(json.dumps({"error": str(exc), "dropped_frames": dropped}))
                    continue
                age_ms = (time.monotonic() - frame.captured_at) * 1000
                if age_ms > args.deadline_ms:
                    dropped += 1
                    continue
                print(
                    json.dumps(
                        {
                            "frame_id": frame.frame_id,
                            "worker_id": result["worker_id"],
                            "backend": result["backend"],
                            "capture_to_result_ms": round(age_ms, 2),
                            "detections": len(result["detections"]),
                            "dropped_frames": dropped,
                        }
                    )
                )
                if not args.headless:
                    annotated = frame.image.copy()
                    for item in result["detections"]:
                        x1, y1, x2, y2 = map(round, item["bbox"])
                        cv2.rectangle(annotated, (x1, y1), (x2, y2), (88, 220, 115), 2)
                        cv2.putText(
                            annotated,
                            f"{item['label']} {item['confidence']:.2f}",
                            (x1, max(20, y1 - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.6,
                            (88, 220, 115),
                            2,
                        )
                    cv2.imshow("Collaborative Edge AI (q to quit)", annotated)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
        except KeyboardInterrupt:
            pass
        finally:
            capture.close()
            if not args.headless:
                cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
