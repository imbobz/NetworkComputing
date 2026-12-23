"""Vector diagrams of the report, drawn with ReportLab graphics (no external tools)."""

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors

INK = colors.HexColor("#1d2733")
MUTED = colors.HexColor("#5b6773")
LINE = colors.HexColor("#8a96a3")
BLUE = colors.HexColor("#257de0")
BLUE_BG = colors.HexColor("#e8f1fc")
ORANGE = colors.HexColor("#f47230")
ORANGE_BG = colors.HexColor("#fdeee6")
AQUA = colors.HexColor("#00a888")
AQUA_BG = colors.HexColor("#e2f6f1")
GREY_BG = colors.HexColor("#f2f4f6")
RED = colors.HexColor("#d8383a")

SANS = "Sans"
SANS_BOLD = "Sans-Bold"
MONO = "Mono"


def _box(d, x, y, w, h, title, lines=(), fill=GREY_BG, stroke=LINE, title_size=8.5):
    d.add(Rect(x, y, w, h, rx=5, ry=5, fillColor=fill, strokeColor=stroke, strokeWidth=0.9))
    top = y + h - 13
    d.add(String(x + w / 2, top, title, fontName=SANS_BOLD, fontSize=title_size,
                 fillColor=INK, textAnchor="middle"))  # fmt: skip
    for i, text in enumerate(lines):
        d.add(String(x + w / 2, top - 11 - i * 9.5, text, fontName=SANS, fontSize=6.8,
                     fillColor=MUTED, textAnchor="middle"))  # fmt: skip


def _arrow(d, x1, y1, x2, y2, color=INK, width=1.0, dash=None, head=4.5, both=False):
    d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=width, strokeDashArray=dash))
    import math

    def head_at(xa, ya, xb, yb):
        angle = math.atan2(yb - ya, xb - xa)
        left = (xb - head * math.cos(angle - 0.4), yb - head * math.sin(angle - 0.4))
        right = (xb - head * math.cos(angle + 0.4), yb - head * math.sin(angle + 0.4))
        d.add(Polygon([xb, yb, *left, *right], fillColor=color, strokeColor=color,
                      strokeWidth=0.5))  # fmt: skip

    head_at(x1, y1, x2, y2)
    if both:
        head_at(x2, y2, x1, y1)


def _label(d, x, y, text, size=6.8, color=MUTED, anchor="middle", font=SANS):
    d.add(String(x, y, text, fontName=font, fontSize=size, fillColor=color, textAnchor=anchor))


def architecture(width=460):
    d = Drawing(width, 245)
    # Cameras and dashboard (left)
    _box(d, 0, 170, 100, 52, "Camera client 1", ["capture thread", "1-frame slot · JPEG"],
         BLUE_BG, BLUE)  # fmt: skip
    _box(d, 0, 100, 100, 52, "Camera client N", ["webcam / video replay", "OpenCV, no AI model"],
         BLUE_BG, BLUE)  # fmt: skip
    _box(d, 0, 22, 100, 52, "Dashboard", ["browser, polls", "/metrics and /workers"])
    # Manager (centre)
    d.add(Rect(150, 22, 140, 200, rx=6, ry=6, fillColor=ORANGE_BG, strokeColor=ORANGE,
               strokeWidth=1.1))  # fmt: skip
    _label(d, 220, 208, "Resource manager", 9, INK, font=SANS_BOLD)
    _label(d, 220, 197, "FastAPI · single event loop")
    for i, (title, sub) in enumerate(
        [
            ("Admission control", "1 frame in flight / camera"),
            ("Scheduler", "static · round robin · resource-aware"),
            ("Registry", "sessions · TTL · quarantine · EWMA"),
            ("Metrics", "latency window · counters"),
        ]
    ):
        y = 150 - i * 40
        d.add(Rect(160, y, 120, 32, rx=4, ry=4, fillColor=colors.white, strokeColor=ORANGE,
                   strokeWidth=0.6))  # fmt: skip
        _label(d, 220, y + 19, title, 7.6, INK, font=SANS_BOLD)
        _label(d, 220, y + 8, sub, 6.3)
    # Workers (right)
    _box(d, 350, 160, 110, 62, "YOLO worker A (CPU)", ["Ultralytics YOLO11n", "1 inference slot",
         "psutil telemetry"], AQUA_BG, AQUA)  # fmt: skip
    _box(d, 350, 80, 110, 62, "YOLO worker B (GPU)", ["CUDA · same model", "1 inference slot",
         "NVML telemetry"], AQUA_BG, AQUA)  # fmt: skip
    _box(d, 350, 22, 110, 40, "Worker …", ["joins at any time"], AQUA_BG, AQUA)
    # Data plane: cameras <-> manager, manager <-> workers (horizontal)
    for y in (196, 126):
        _arrow(d, 100, y, 150, y, both=True)
    _label(d, 125, 200, "/detect", 6.2, INK)
    _label(d, 125, 130, "/detect", 6.2, INK)
    _arrow(d, 100, 48, 150, 48, dash=[2, 2])
    for y in (204, 124):
        _arrow(d, 290, y, 350, y, both=True)
        _label(d, 320, y + 4, "/infer", 6.2, INK)
    # Control plane: worker -> manager heartbeats (dashed)
    for y in (172, 92, 40):
        _arrow(d, 350, y, 290, y, AQUA, 0.9, [3, 2])
        _label(d, 320, y + 4, "heartbeat", 6.0, AQUA)
    _label(d, 0, 4, "Solid: frames and detections (HTTP).  Dashed green: registration and heartbeats "
           "(CPU/RAM/GPU, inference EWMA), initiated by the worker.", 6.5, MUTED, anchor="start")  # fmt: skip
    return d


def sequence(width=460):
    d = Drawing(width, 280)
    cols = {"Camera": 40, "Manager": 175, "Worker A": 310, "Worker B": 420}
    for name, x in cols.items():
        d.add(Rect(x - 38, 258, 76, 18, rx=3, ry=3, fillColor=GREY_BG, strokeColor=LINE))
        _label(d, x, 264, name, 7.8, INK, font=SANS_BOLD)
        d.add(Line(x, 258, x, 6, strokeColor=LINE, strokeWidth=0.6, strokeDashArray=[2, 2]))

    def msg(y, a, b, text, color=INK, dash=None, align="middle"):
        x1, x2 = cols[a], cols[b]
        _arrow(d, x1, y, x2, y, color, 0.9, dash)
        _label(d, (x1 + x2) / 2, y + 3, text, 6.5, color)

    def note(y, col, text, color=MUTED, left=False):
        x = cols[col]
        _label(d, x - 4 if left else x + 4, y, text, 6.3, color, anchor="end" if left else "start")

    msg(245, "Worker A", "Manager", "register (model, device, measured cost)", AQUA, [3, 2])
    msg(232, "Worker B", "Manager", "register + heartbeat every 2 s", AQUA, [3, 2])
    msg(210, "Camera", "Manager", "POST /detect (JPEG, camera_id, frame_id, deadline)")
    note(198, "Manager", "admit camera · filter online + model")
    note(189, "Manager", "select + reserve (no await in between)")
    msg(172, "Manager", "Worker A", "POST /infer")
    d.add(
        Line(cols["Worker A"] - 6, 165, cols["Worker A"] + 6, 153, strokeColor=RED, strokeWidth=1.4)
    )
    d.add(
        Line(cols["Worker A"] - 6, 153, cols["Worker A"] + 6, 165, strokeColor=RED, strokeWidth=1.4)
    )
    note(158, "Worker A", "  crash / timeout", RED)
    msg(140, "Worker A", "Manager", "connection error", RED, [2, 2])
    note(128, "Manager", "quarantine A 3 s · release slot", RED)
    note(119, "Manager", "retry within remaining deadline")
    msg(102, "Manager", "Worker B", "POST /infer (attempt 2)")
    note(90, "Worker B", "decode · YOLO", left=True)
    msg(74, "Worker B", "Manager", "InferenceResult (task_seq, timings)")
    note(62, "Manager", "validate identity · update EWMA")
    msg(42, "Manager", "Camera", "DetectionResult (attempts = 2)")
    note(30, "Camera", "drop if older than deadline")
    return d


def evolution(width=460):
    d = Drawing(width, 120)
    _box(d, 0, 10, 205, 100, "Iteration 1 — single inference server", [
        "React PWA (camera in the browser)", "WebSocket stream to FastAPI + ONNX Runtime",
        "dynamic batching on one machine", "on-device fallback (ONNX Runtime Web)",
        "Docker Compose · Caddy HTTPS · Prometheus",
    ], BLUE_BG, BLUE)  # fmt: skip
    _box(d, 255, 10, 205, 100, "Iteration 2 — collaborative edge AI", [
        "several compute workers on the LAN", "central resource manager + registry",
        "3 scheduling policies · failover", "heartbeat telemetry (CPU / RAM / GPU)",
        "reproducible benchmark + dashboard",
    ], AQUA_BG, AQUA)  # fmt: skip
    _arrow(d, 210, 60, 250, 60, INK, 1.4, head=6)
    _label(d, 230, 66, "scale out", 6.5, INK)
    return d


def stale_heartbeat(width=460):
    """Timeline of the race between a heartbeat and a result (found during evaluation)."""
    d = Drawing(width, 150)
    worker_y, manager_y = 112, 52
    for name, y in (("GPU worker", worker_y), ("Manager's view", manager_y)):
        _label(d, 0, y - 3, name, 7.5, INK, anchor="start", font=SANS_BOLD)
        d.add(Line(75, y, width - 5, y, strokeColor=LINE, strokeWidth=0.6))
    # Worker timeline: task 41 then idle.
    d.add(Rect(100, worker_y - 8, 100, 16, fillColor=AQUA_BG, strokeColor=AQUA))
    _label(d, 150, worker_y - 3, "running task 41", 6.6, INK)
    d.add(Rect(200, worker_y - 8, 255, 16, fillColor=colors.white, strokeColor=LINE))
    _label(d, 327, worker_y - 3, "idle", 6.6, MUTED)
    # Manager timeline.
    d.add(Rect(100, manager_y - 8, 112, 16, fillColor=GREY_BG, strokeColor=LINE))
    _label(d, 156, manager_y - 3, "busy (task 41)", 6.6, INK)
    d.add(Rect(212, manager_y - 8, 38, 16, fillColor=colors.HexColor("#e7f7ea"), strokeColor=AQUA))
    _label(d, 231, manager_y - 3, "idle", 6.6, AQUA)
    d.add(Rect(250, manager_y - 8, 150, 16, fillColor=colors.HexColor("#fbe3e3"), strokeColor=RED))
    _label(d, 325, manager_y - 3, "busy again (wrong)", 6.6, RED, font=SANS_BOLD)
    d.add(Rect(400, manager_y - 8, 55, 16, fillColor=colors.HexColor("#e7f7ea"), strokeColor=AQUA))
    _label(d, 427, manager_y - 3, "idle", 6.6, AQUA)
    # Messages.
    _arrow(d, 130, worker_y - 8, 250, manager_y + 8, AQUA, 0.9, [3, 2])
    _label(d, 158, 86, "heartbeat sampled during task 41", 6.3, AQUA, anchor="end")
    _label(d, 158, 78, "(active = 1), delivered late", 6.3, AQUA, anchor="end")
    _arrow(d, 200, worker_y - 8, 212, manager_y + 8, INK, 0.9)
    _label(d, 206, 96, "result 41", 6.3, INK, anchor="start")
    _arrow(d, 390, worker_y - 8, 400, manager_y + 8, AQUA, 0.9, [3, 2])
    _label(d, 393, 96, "next heartbeat", 6.3, AQUA, anchor="start")
    _label(d, 325, 30, "frames go to the slow CPU worker for up to one heartbeat interval",
           6.3, RED)  # fmt: skip
    _label(d, 0, 8, "Fix: the heartbeat carries active_task_seq = 41. The manager has already received "
           "result 41, so it discards the busy report as stale.", 7, INK, anchor="start")  # fmt: skip
    return d
