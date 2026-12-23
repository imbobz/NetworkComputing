"""Build the project report (PDF) from docs/report/data.

    python docs/report/collect.py        # after running the benchmarks (optional)
    python docs/report/build_report.py   # -> docs/report/Collaborative_Edge_AI_Report.pdf

Needs the report extra: pip install -e ".[report]".
"""

import json
import sys
from datetime import date
from pathlib import Path

from reportlab.lib.units import mm
from reportlab.platypus import NextPageTemplate, PageBreak, Paragraph, Spacer, Table, TableStyle

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import diagrams  # noqa: E402
from layout import ACCENT, INK, MUTED, TEXT_W, Builder, Report, S  # noqa: E402

DATA = HERE / "data"
BUILD = HERE / "build"
OUTPUT = HERE / "Collaborative_Edge_AI_Report.pdf"

# Edit these for the cover page.
TITLE = "Collaborative Edge AI"
SUBTITLE = "Dynamic resource allocation for real-time object detection on a local network"
AUTHORS = ["Elliot Masina", "Julien Brunet", "August Sagaert"]
COURSE = "Network Computing — course project"
REPORT_DATE = date(2026, 12, 23)


def load(name, default=None):
    path = DATA / name
    return json.loads(path.read_text()) if path.exists() else default


def fmt(value, digits=1):
    return "—" if value is None else f"{value:,.{digits}f}"


def cover(b: Builder):
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph as P

    title = ParagraphStyle("t", fontName="Sans-Bold", fontSize=28, leading=33, textColor=INK)
    sub = ParagraphStyle("s", fontName="Sans", fontSize=13.5, leading=18, textColor=MUTED)
    meta = ParagraphStyle("m", fontName="Sans", fontSize=10, leading=15, textColor=INK)
    kicker = ParagraphStyle("k", fontName="Sans-Bold", fontSize=9, leading=12, textColor=ACCENT)
    b.story += [
        Spacer(1, 45 * mm),
        P(COURSE.upper(), kicker),
        Spacer(1, 6),
        P(TITLE, title),
        Spacer(1, 6),
        P(SUBTITLE, sub),
        Spacer(1, 14 * mm),
    ]
    rule = Table([[""]], colWidths=[TEXT_W], rowHeights=[1])
    rule.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, -1), 1.2, ACCENT)]))
    b.story += [rule, Spacer(1, 8)]
    b.story.append(P(f"<b>Author{'s' if len(AUTHORS) > 1 else ''}:</b> {', '.join(AUTHORS)}", meta))
    b.story.append(P(f"<b>Date:</b> {REPORT_DATE:%d %B %Y}", meta))
    b.story.append(
        P("<b>Repository branch:</b> <font name='Mono'>collaborative-edge-ai</font>", meta)
    )
    b.story += [Spacer(1, 60 * mm)]
    b.story.append(P(
        "A camera sends frames to a resource manager, which allocates every frame to one of several "
        "compute workers on the local network (CPU or GPU), based on live telemetry and measured "
        "inference cost. This report describes the requirements, architecture, technology choices, "
        "implementation, verification and experimental evaluation of the system, and discusses the "
        "difficulties met during the project.", S["center"]))  # fmt: skip
    b.story += [NextPageTemplate("main"), PageBreak()]


def abstract_and_toc(b: Builder, r: dict):
    b.story.append(Paragraph("Abstract", S["h1"]))
    b.p(
        "Edge devices such as cameras rarely have the compute power to run a modern object "
        "detector at video rate, while other machines on the same local network often sit idle. "
        "This project builds and evaluates <i>Collaborative Edge AI</i>, a prototype that offloads "
        "object detection from camera clients to a pool of heterogeneous compute workers. A central "
        "resource manager keeps a registry of workers fed by heartbeats (CPU, RAM and GPU "
        "utilisation, measured inference time) and allocates every frame with one of three "
        "policies: a fixed (static) assignment, round robin, and a resource-aware policy that "
        "minimises an estimate of completion time. Admission control, per-frame deadlines and "
        "bounded failover keep results fresh and the system responsive under overload and worker "
        "crashes. The system is written in Python with FastAPI, HTTPX and Ultralytics YOLO11n. "
        f"{r['abstract_results']} During the evaluation we found and fixed two weaknesses of the "
        "initial prototype: a cold-start bias of the resource-aware policy and a race between "
        "heartbeats and results that made an idle worker look busy. The report closes with the "
        "limitations of the prototype and directions for future work.",
        "abstract",
    )  # fmt: skip
    b.story.append(PageBreak())
    b.story.append(Paragraph("Contents", S["h1"]))
    b.toc()
    b.story.append(PageBreak())


def introduction(b: Builder):
    b.h1("Introduction")
    b.h2("Context")
    b.p(
        "Real-time computer vision is moving from the cloud to the <i>edge</i>: the network that "
        "is physically close to where the data is produced. Processing a video stream on a remote "
        "data centre costs bandwidth, adds wide-area latency and raises privacy concerns, while "
        "processing it on the camera itself is limited by the camera's processor and battery. "
        "Edge computing places the computation in between, on machines of the local network. In a "
        "laboratory, a home or a small company, such machines exist already: desktops, laptops, a "
        "server with a GPU. Their capacity is heterogeneous and changes over time, because they "
        "are also used for other work and can join or leave the network at any moment."
    )  # fmt: skip
    b.p(
        "The question addressed by this project is therefore a <b>network computing</b> question "
        "rather than a pure machine-learning one: <i>how should the frames produced by cameras be "
        "distributed over a dynamic set of heterogeneous computers so that results are fast, "
        "fresh and reliable?</i> The object detector itself is an off-the-shelf pretrained model "
        "(YOLO); the contribution lies in discovery, telemetry, scheduling, admission control, "
        "fault tolerance and measurement."
    )  # fmt: skip
    b.h2("Objectives")
    b.bullets([
        "<b>Offload</b> object detection from lightweight camera clients that never load an AI "
        "model to compute workers on the local network.",
        "<b>Discover and monitor</b> workers automatically: registration, periodic heartbeats with "
        "CPU / RAM / GPU telemetry and measured inference times, expiry of silent workers.",
        "<b>Allocate dynamically</b> each frame to a worker, and compare a resource-aware policy "
        "with two baselines (static assignment and round robin).",
        "<b>Stay responsive under overload and failures</b>: never build an unbounded queue, drop "
        "stale frames, retry on another worker when one fails, within the frame's deadline.",
        "<b>Measure</b> the system reproducibly: throughput, latency distribution, completion "
        "ratio, distribution of work across workers, and recovery after a crash.",
    ])  # fmt: skip
    b.h2("Contributions and structure of the report")
    b.p(
        "The project delivered a working prototype (camera client, resource manager, compute "
        "worker, live dashboard), an automated test suite, a load generator, and an experimental "
        "study on real hardware. Section 2 lists the requirements; Section 3 explains how the "
        "project evolved from a first single-server design; Section 4 presents the architecture "
        "and Section 5 the resource-management mechanisms in detail. Section 6 justifies the "
        "technology choices and Section 7 describes the implementation. Section 8 covers testing; "
        "Section 9 the experimental evaluation. Section 10 discusses the difficulties encountered "
        "and how they were solved, Section 11 what made the work easier, and Section 12 the "
        "limitations and future work, before the conclusion."
    )  # fmt: skip


def requirements(b: Builder):
    b.h1("Requirements and scope")
    b.h2("Functional requirements")
    b.table(
        ["ID", "Requirement", "Where it is met"],
        [
            ["F1", "A camera client captures webcam or video frames, sends them for detection and "
                   "displays the boxes, without loading any AI model.", "camera/"],
            ["F2", "Compute workers run a pretrained detector (YOLO) on CPU or GPU and return "
                   "labelled boxes in image pixels.", "worker/inference.py"],
            ["F3", "Workers register themselves with the manager and send periodic heartbeats "
                   "with resource telemetry.", "worker/heartbeat.py"],
            ["F4", "The manager allocates every frame to an available, compatible worker with a "
                   "selectable policy: static, round robin or resource-aware.",
             "manager/scheduler.py"],
            ["F5", "A worker that crashes or stops responding is detected and avoided; the frame is "
                   "retried on another worker.", "manager/main.py, registry.py"],
            ["F6", "A dashboard shows the worker fleet, live throughput / latency and recent "
                   "detections, and can run a single-image test.", "dashboard/"],
            ["F7", "A load generator replays images or video for N cameras at a fixed rate and "
                   "exports per-request measurements.", "benchmarks/"],
        ],
        [1, 9, 3.2],
        "Functional requirements.",
        bold_first=True,
    )  # fmt: skip
    b.h2("Non-functional requirements")
    b.table(
        ["ID", "Requirement", "Design answer"],
        [
            ["N1", "<b>Freshness over completeness</b>: a late detection is useless for live "
                   "video.", "Latest-frame buffer, per-frame deadline, HTTP 429 instead of a queue"],
            ["N2", "<b>Bounded resource use</b> on every node, even under overload or hostile "
                   "input.", "1 slot per worker, 1 frame in flight per camera, 5 MiB / 20 MP limits"],
            ["N3", "<b>Availability</b>: no single worker failure may stop the service.",
             "Heartbeat TTL, quarantine, bounded retries"],
            ["N4", "<b>Heterogeneity</b>: CPU and GPU workers, different speeds, same API.",
             "Measured cost per worker, device-aware pressure term"],
            ["N5", "<b>Elasticity</b>: workers can join and leave without configuration of the "
                   "manager.", "Worker-initiated registration with session IDs"],
            ["N6", "<b>Observability and reproducibility</b> of every experiment.",
             "Metrics endpoint, CSV/JSON exports, pinned dependencies (uv.lock)"],
            ["N7", "<b>Portability</b>: Windows and Linux laptops of the team.",
             "Pure Python, no compiled components of our own"],
        ],
        [1, 7, 6],
        "Non-functional requirements and the design answer to each.",
        bold_first=True,
    )  # fmt: skip
    b.h2("Scope")
    b.p(
        "The prototype targets a <b>trusted private LAN</b>. Authentication, encrypted transport, "
        "multi-manager replication, model training and accuracy evaluation are explicitly out of "
        "scope: accuracy is that of the pretrained checkpoint. Every worker exposes one inference "
        "slot (capacity 1); batching and model partitioning are not part of this version."
    )  # fmt: skip


def evolution(b: Builder):
    b.h1("Project evolution")
    b.p(
        "The project went through two iterations, visible in the history of the repository "
        "(<font name='Mono'>main</font> and <font name='Mono'>collaborative-edge-ai</font> "
        "branches). Explaining the first one clarifies several choices of the second."
    )  # fmt: skip
    b.drawing(diagrams.evolution(), "From a single inference server to a collaborative pool of "
              "workers.")  # fmt: skip
    b.h2("Iteration 1: a single, highly optimised inference server")
    b.p(
        "The first version was a web application (React progressive web app) that streamed camera "
        "frames from a phone or a computer over a WebSocket to one Python inference server "
        "(FastAPI + ONNX Runtime). The effort went into making <i>one</i> machine fast: the YOLO "
        "weights were exported once to ONNX with non-maximum suppression inside the graph, so the "
        "server image no longer needed PyTorch (about 490 MB instead of several gigabytes); frames "
        "of concurrent streams were grouped by a dynamic batcher; 16:9 frames used rectangular "
        "inference (640×384 instead of 640×640); each client kept two frames in flight to overlap "
        "network and computation. The browser could also run the same ONNX file locally (WebGPU or "
        "WebAssembly) and an <i>auto</i> mode chose between the server and the device from measured "
        "latencies, battery level and server availability. Everything was deployed with Docker "
        "Compose behind Caddy (automatic HTTPS, which browsers require for camera access) with "
        "Prometheus and Grafana monitoring."
    )  # fmt: skip
    b.h2("Why the project moved to a collaborative design")
    b.p(
        "Iteration 1 answered \"how fast can one server be?\" but not the question at the heart of "
        "the course: <i>how to share work between several computers of a network</i>. Its only "
        "offloading decision was binary (device or server), and the server was a single point of "
        "failure and a fixed capacity limit. Iteration 2 therefore keeps the problem (real-time "
        "detection from cameras) but changes the topology: any number of compute workers, a "
        "resource manager that discovers and monitors them, and explicit scheduling policies that "
        "can be compared experimentally. Several lessons were carried over: keeping heavy "
        "dependencies away from components that do not need them (the camera never imports YOLO), "
        "strict limits on untrusted images, the latest-frame principle, and measuring before "
        "optimising."
    )  # fmt: skip


def architecture(b: Builder):
    b.h1("System architecture")
    b.h2("Overview")
    b.p(
        "The system has a <b>centralised control plane</b> and a <b>distributed data plane</b>. Four "
        "kinds of processes communicate over HTTP on the local network (Figure 2):"
    )  # fmt: skip
    b.bullets([
        "<b>Camera clients</b> capture frames, keep only the latest one, encode it as JPEG and send "
        "it to the manager. They know a single URL and never load a model.",
        "The <b>resource manager</b> is the only entry point for detection. It admits or rejects "
        "each frame, selects a worker, relays the image, validates the answer and records metrics. "
        "It never loads a model either.",
        "<b>Compute workers</b> load one model on one device (CPU or a CUDA GPU), register "
        "themselves, send heartbeats and serve <font name='Mono'>POST /infer</font>.",
        "The <b>dashboard</b>, a static web page served by the manager, polls the manager's "
        "metrics and registry and lets a user submit a test image.",
    ])  # fmt: skip
    b.drawing(diagrams.architecture(), "Architecture. Solid arrows: data plane (frames and "
              "detections). Dashed arrows: control plane (registration and heartbeats), always "
              "initiated by the worker.")  # fmt: skip
    b.p(
        "Discovery is <i>worker-initiated</i>: a worker is started with the manager's URL and the "
        "URL at which the manager can reach it (<font name='Mono'>--advertise-url</font>). This "
        "avoids broadcast or multicast discovery, which is often blocked on campus and enterprise "
        "networks, and lets a worker join at any time without reconfiguring the manager."
    )  # fmt: skip
    b.h2("Request lifecycle")
    b.p("Figure 3 follows one frame through the system, including a failover:")
    b.bullets([
        "The camera overwrites a single capture slot continuously; its sender takes the newest "
        "frame, resizes it to 640 px wide, encodes it and sends one request with its "
        "<font name='Mono'>camera_id</font>, <font name='Mono'>frame_id</font> and remaining "
        "deadline.",
        "The manager admits the request only if this camera has no other frame in flight, then "
        "reads the bounded payload.",
        "It filters the registry: workers whose last heartbeat is recent, which are not in "
        "quarantine, and which serve the requested model. The policy selects one worker, and its "
        "slot is reserved <i>in the same synchronous step</i> (Section 5.4).",
        "The image is forwarded with a timeout equal to the remaining deadline (at most the "
        "per-attempt timeout). The worker reserves its own slot, decodes the image and runs the "
        "model on a dedicated thread.",
        "The manager checks that the answer belongs to the right worker, camera, frame and model, "
        "updates the worker's timing estimates, releases the slot and answers the camera. On a "
        "connection error, timeout, 5xx or malformed answer, the worker is quarantined and the "
        "frame is retried on another worker if the deadline allows it.",
        "The camera discards a result that arrives after the frame's deadline.",
    ], numbered=True)  # fmt: skip
    b.drawing(diagrams.sequence(), "Sequence of a frame whose first worker fails. Selection and "
              "reservation happen without yielding the event loop, so two concurrent requests can "
              "never reserve the same slot.")  # fmt: skip
    b.h2("Interfaces")
    b.p(
        "All messages are JSON validated by Pydantic models shared by every component "
        "(<font name='Mono'>shared/schemas.py</font>); unknown fields, NaN and infinity are "
        "rejected. Images travel as multipart uploads. Boxes are <font name='Mono'>[x1, y1, x2, "
        "y2]</font> in pixels of the submitted image."
    )  # fmt: skip
    b.table(
        ["Component", "Method and path", "Purpose"],
        [
            ["Manager", "POST /workers/register", "Register worker ID, session, URL, model, "
                                                   "device, initial cost estimate"],
            ["Manager", "POST /workers/heartbeat", "CPU / RAM / GPU telemetry, active task, "
                                                    "inference EWMA"],
            ["Manager", "POST /detect", "Image + camera_id, frame_id, optional model, deadline_ms"],
            ["Manager", "GET /workers, /metrics, /health", "Registry, rolling statistics, "
                                                            "liveness"],
            ["Worker", "POST /infer", "Image + camera_id, frame_id; returns detections and timings"],
            ["Worker", "GET /health", "Liveness, backend, model, active tasks"],
        ],
        [2, 4.2, 7],
        "HTTP interfaces. Status codes carry meaning: 429 busy (retry with a fresher frame), 503 no "
        "worker or retries exhausted, 504 deadline exceeded, 413/422 invalid image.",
    )  # fmt: skip


def resource_management(b: Builder):
    b.h1("Resource management")
    b.h2("Registration, heartbeats and liveness")
    b.p(
        "At start-up a worker loads its model, runs warm-up predictions, then registers with a "
        "fresh <b>session UUID</b>. It then sends a heartbeat every 2 seconds containing CPU and "
        "RAM utilisation (psutil), GPU and GPU-memory utilisation when NVML is available, whether "
        "a task is running, and the exponentially weighted moving average (EWMA) of its inference "
        "time. A worker whose last heartbeat is older than the TTL (6 s) is ineligible; there is no "
        "clean-up thread, eligibility is recomputed from a monotonic clock each time it is needed. "
        "If the manager restarts, it answers heartbeats with 404 and the workers register again "
        "automatically. A restarted worker carries a new session ID and replaces the old entry; a "
        "late completion from the old session releases the old entry, never the new one."
    )  # fmt: skip
    b.h2("Scheduling policies")
    b.p(
        "All policies share the same eligibility rules (online, compatible model, free slot) and "
        "the same admission control, so that experiments compare only the selection rule:"
    )  # fmt: skip
    b.bullets([
        "<b>Static</b>: every frame goes to one configured worker. It is the \"no distribution\" "
        "baseline; it deliberately does not fail over, so that it stays a meaningful baseline.",
        "<b>Round robin</b>: a cursor walks the ring of live compatible workers and skips busy "
        "ones. It distributes work but ignores speed differences.",
        "<b>Resource-aware</b>: chooses the eligible worker that minimises the estimated "
        "completion time below.",
    ])  # fmt: skip
    b.code("""
pressure_i = max(memory_percent_i, compute_utilisation_i) / 100
score_i    = transport_ewma_i + inference_ewma_i * (1 + active_i) * (1 + 0.25 * pressure_i)

compute_utilisation = CPU % for a CPU worker, GPU % for a GPU worker
EWMA update:  new = 0.25 * observed + 0.75 * previous
transport  = dispatch time measured by the manager - time spent inside the worker
""")  # fmt: skip
    b.p(
        "The estimate combines what the manager <i>measures</i> (transport overhead of each "
        "dispatch, inference time returned by the worker) with what the worker <i>reports</i> "
        "(utilisation). The pressure term penalises a worker whose machine is loaded by other "
        "work, which the inference EWMA would only notice later. The "
        "<font name='Mono'>(1 + active)</font> factor prepares multi-slot workers; with one slot, "
        "busy workers are filtered out before scoring."
    )  # fmt: skip
    b.h2("Admission control and freshness")
    b.p(
        "The system has <b>no server-side queue</b>. A camera may have only one frame in flight, "
        "and a worker only one task; a frame that cannot be served immediately receives HTTP 429 "
        "and the camera simply sends a newer frame later. For live video this is the right "
        "trade-off: queuing old frames would increase latency without bound under overload, "
        "whereas dropping them keeps every delivered result fresh. On the camera side, a capture "
        "thread continuously replaces a single-frame buffer, so the sender always encodes the most "
        "recent image, and a result older than the deadline is discarded."
    )  # fmt: skip
    b.h2("Concurrency control")
    b.p(
        "The manager runs on a single asyncio event loop. Selecting a worker and incrementing its "
        "reservation counter happen in the same synchronous function, without any "
        "<font name='Mono'>await</font> in between; consequently two concurrent requests can never "
        "choose the same free slot, and no lock is needed. On the worker, inference runs on a "
        "dedicated single-thread executor, which (i) respects the fact that an Ultralytics model "
        "instance is not thread-safe, and (ii) keeps the event loop free to answer health checks "
        "and send heartbeats during a long inference. If the manager gives up on a request "
        "(timeout), the HTTP handler is cancelled but a running CPU/GPU computation cannot be "
        "interrupted: the worker keeps its slot reserved until the computation really finishes, "
        "so cancellation can never overbook the model."
    )  # fmt: skip
    b.h2("Failure handling")
    b.p(
        "A connection error, timeout, HTTP 429/5xx, malformed answer or answer for another task "
        "<b>quarantines</b> the worker for 3 seconds and the frame is retried on a different "
        "worker, up to 2 attempts and always within the frame's deadline. A crashed worker is thus "
        "avoided immediately after the first failed dispatch, without waiting for its heartbeat to "
        "expire; it becomes eligible again after the cool-down if its heartbeats resumed. Retries "
        "can compute the same frame twice if a response is lost; because detection has no side "
        "effect, the delivery guarantee is <i>best effort with possible duplicate computation</i>, "
        "not exactly-once."
    )  # fmt: skip
    b.h2("Improvements made during the evaluation")
    b.p(
        "Running the experiments of Section 9 revealed two weaknesses of the initial prototype. "
        "Both were fixed in the code, covered by tests, and their effect is measured in "
        "Section 9.6."
    )  # fmt: skip
    b.h3("Cold-start bias of the resource-aware policy")
    b.p(
        "Every YOLO worker initially registered with the same default estimate of 250 ms, and the "
        "policy has no exploration. Under light load the tie between equal estimates is broken by "
        "the pressure term, then by worker ID; the chosen worker's measured time (tens of "
        "milliseconds) quickly fell below 250 ms, and the other worker was never tried, even if it "
        "was several times faster. Which worker wins is thus decided by its name or by unrelated "
        "load, not by its speed. <b>Fix:</b> the worker now times five predictions after its "
        "warm-up and registers the median as its initial estimate "
        "(<font name='Mono'>worker/inference.py</font>); "
        "<font name='Mono'>--initial-inference-ms</font> remains available as an override."
    )  # fmt: skip
    b.h3("Race between heartbeats and results")
    b.p(
        "A heartbeat is sampled on the worker, then travels to the manager. If it is sampled while "
        "a task is running but arrives after the result of that task, the manager marked the "
        "worker busy again although it was idle, until the next heartbeat. Under the resource-aware "
        "policy, the fast GPU worker occasionally looked busy for a whole heartbeat interval and the "
        "frames went to the slow CPU worker (Figure 4). <b>Fix:</b> each task receives a sequence "
        "number per worker session; results carry it, heartbeats carry the sequence number of the "
        "task that was running when they were sampled, and the manager ignores a busy report for a "
        "task whose result it has already received (<font name='Mono'>manager/registry.py</font>). "
        "A genuinely running task, for instance a direct request that bypassed the manager, is "
        "still reported."
    )  # fmt: skip
    b.drawing(diagrams.stale_heartbeat(), "The stale-heartbeat race and its fix.")


def technologies(b: Builder, env: dict):
    b.h1("Technology choices")
    b.p(
        "Choices were guided by four criteria: fitness for an I/O-bound network service, the "
        "ability of a two-person team to master the stack in a few weeks, portability to the "
        "team's Windows and Linux laptops, and the ease of measuring what the system does."
    )  # fmt: skip
    b.table(
        ["Concern", "Choice", "Alternatives considered", "Rationale"],
        [
            ["Language", "Python 3.11+", "Go, Rust, C++", "The whole AI ecosystem (PyTorch, "
             "Ultralytics, OpenCV) is Python-first; one language for every component. The "
             "service is I/O-bound, so asyncio is sufficient; heavy work runs in native code."],
            ["Web framework", "FastAPI + Uvicorn", "Flask, aiohttp, gRPC",
             "Native asyncio, request validation and OpenAPI docs generated from type hints, "
             "lifespan hooks for model loading. gRPC would be faster but harder to inspect, test "
             "and call from a browser dashboard."],
            ["Protocol", "HTTP/1.1, multipart JPEG, JSON", "WebSocket, gRPC streaming, MQTT, raw "
             "UDP", "Request/response matches \"one frame, one result\"; status codes express "
             "busy/unavailable/deadline; debuggable with curl. Iteration 1 used a WebSocket; here "
             "independent requests make retries on another worker trivial."],
            ["HTTP client", "HTTPX (async)", "aiohttp, requests", "Same API sync and async, "
             "fine-grained timeouts, and a mock transport that let us test the manager against "
             "simulated workers without opening sockets."],
            ["Validation", "Pydantic v2", "dataclasses, marshmallow", "One schema module shared by "
             "every process is the protocol specification; strict mode rejects malformed peers."],
            ["Detector", "Ultralytics YOLO11n", "YOLO26, SSD, DETR, ONNX Runtime directly",
             "State-of-the-art accuracy/speed trade-off for real time, one API for CPU and CUDA, "
             "automatic weight download. The nano variant runs at video rate even on a CPU."],
            ["Telemetry", "psutil, NVML (nvidia-ml-py)", "Prometheus node exporter",
             "Cross-platform CPU/RAM, direct GPU utilisation; no extra service to deploy. NVML is "
             "optional so CPU-only workers have no NVIDIA dependency."],
            ["Camera", "OpenCV", "PyAV, GStreamer", "Webcam and video file with one API, JPEG "
             "encoding, display of boxes; installed only on camera machines."],
            ["Dashboard", "Static HTML/CSS/JS", "React (used in iteration 1), Grafana",
             "Served by the manager itself, zero build step, no extra process."],
            ["Quality", "pytest, pytest-asyncio, Ruff, uv", "unittest, flake8+black, pip-tools",
             "Fast async tests; one tool for lint and format; uv.lock pins the exact "
             "environment for reproducible experiments."],
        ],
        [2.2, 2.6, 2.9, 7.3],
        "Main technology choices.",
        bold_first=True,
    )  # fmt: skip
    b.p(
        "<b>Why HTTP rather than a message broker?</b> A broker (MQTT, RabbitMQ, Redis streams) "
        "would decouple cameras and workers and provide queues for free. But queues are precisely "
        "what a live-video system must avoid (Section 5.3), a broker is one more process to deploy "
        "and secure, and it would hide the per-request timing we wanted to measure. Direct HTTP "
        "keeps the scheduling decision explicit in our code."
    )  # fmt: skip
    b.p(
        "<b>Why a central manager rather than peer-to-peer?</b> A central scheduler sees the whole "
        "fleet and makes a consistent decision with no distributed consensus, which is the right "
        "level of complexity for a LAN prototype. The cost is a single point of failure and a "
        "relay hop for every image, both quantified and discussed in Sections 9 and 12."
    )  # fmt: skip


def implementation(b: Builder, loc: dict):
    b.h1("Implementation")
    b.h2("Code organisation")
    b.table(
        ["Package", "Responsibility", "Lines"],
        [
            ["camera/", "Latest-frame capture thread, JPEG encoding, offload, display", loc.get("camera", "")],
            ["manager/", "HTTP API, registry, scheduler, failover, metrics, dashboard hosting",
             loc.get("manager", "")],
            ["worker/", "Model engines (YOLO and simulated), serialized inference, heartbeats",
             loc.get("worker", "")],
            ["shared/", "Wire contracts (Pydantic) and safe image validation", loc.get("shared", "")],
            ["dashboard/", "Live monitor and single-image test page (HTML/CSS/JS)",
             loc.get("dashboard", "")],
            ["benchmarks/", "Load generator, experiment matrix runner, relay-overhead benchmark",
             loc.get("benchmarks", "")],
            ["tests/", "Scheduling, concurrency, API, deadline, cancellation tests", loc.get("tests", "")],
            ["scripts/", "One-command demo (PowerShell) and live cluster verification",
             loc.get("scripts", "")],
        ],
        [2.2, 8.5, 1.3],
        "Repository layout (non-blank lines of code).",
        align_right=(2,),
        bold_first=True,
    )  # fmt: skip
    b.h2("Camera client")
    b.p(
        "<font name='Mono'>LatestCapture</font> runs a daemon thread that reads frames from OpenCV "
        "and replaces a single slot guarded by a condition variable; when replaying a file it paces "
        "reads to the video's native frame rate so that a replay behaves like a live camera. The "
        "sender loop takes the newest frame, counts the frames it skipped, discards a frame whose "
        "remaining deadline is below 50 ms, encodes it (JPEG quality 80, 640 px wide) and sends it. "
        "Every result is logged as a JSON line with its capture-to-result latency, so a camera run "
        "is itself a measurement."
    )  # fmt: skip
    b.h2("Worker")
    b.p(
        "The worker is a FastAPI application whose lifespan hook loads the engine on the inference "
        "thread, registers with the manager and starts the heartbeat task. Two engines implement "
        "the same <font name='Mono'>predict(image)</font> interface: the YOLO engine and a "
        "<b>simulated engine</b> that sleeps for a configured delay and returns a box labelled "
        "<font name='Mono'>SIMULATED</font>. The latter lets us test and benchmark the "
        "orchestration on any laptop, with exactly controlled worker speeds; its results are always "
        "labelled as simulated and are never mixed with real detections in one experiment (the "
        "benchmark refuses mixed fleets). Images are validated before decoding: at most 5 MiB, JPEG "
        "or PNG only, at most 20 megapixels, and decompression bombs are rejected."
    )  # fmt: skip
    b.h2("Manager")
    b.p(
        "The manager keeps all state in memory: the registry (one <font name='Mono'>Node</font> per "
        "worker with its registration, telemetry, EWMAs, reservations and quarantine deadline), "
        "the set of cameras with a frame in flight, and rolling metrics (last 5,000 latencies, "
        "completions of the last 10 seconds, last 30 detections, counters for every outcome). "
        "Durations are measured with monotonic clocks on each host, so no clock synchronisation "
        "between machines is required. The response returned to the camera includes the timing of "
        "every stage (inference, worker, dispatch, manager, transport) and the number of attempts, "
        "which makes each request self-describing."
    )  # fmt: skip
    b.h2("Measurement tools")
    b.p(
        "<font name='Mono'>benchmarks/benchmark.py</font> emulates N cameras at a fixed rate with at "
        "most one request in flight per camera; a tick that occurs while a request is pending is "
        "recorded as a <i>client drop</i>, so the denominator always counts every offered frame. It "
        "writes one CSV row per offered frame, a summary and periodic resource snapshots. For this "
        "report we added <font name='Mono'>benchmarks/matrix.py</font>, which automates the "
        "protocol of the evaluation plan (start the workers once, restart the manager for each "
        "policy, warm up, rotate the policy order between repetitions, optionally pin processes to "
        "CPU cores and inject a worker crash), and <font name='Mono'>benchmarks/overhead.py</font>, "
        "which isolates the cost of the manager hop."
    )  # fmt: skip


def testing(b: Builder, n_tests: int):
    b.h1("Testing and verification")
    b.p(
        f"The automated suite contains <b>{n_tests} tests</b> (pytest, run in about two seconds) "
        "and focuses on the properties that are hard to observe manually: concurrency, failure "
        "paths and accounting. Workers are replaced by HTTPX mock transports or by the simulated "
        "engine, so the suite needs neither a GPU nor a network."
    )  # fmt: skip
    b.table(
        ["Area", "What is verified"],
        [
            ["Scheduling", "Round robin order and capacity; resource-aware choice from observed "
                           "times and transport cost; static policy never changes worker or model; "
                           "stale or quarantined workers are never selected"],
            ["Registry", "Registration retries keep reservations; a restarted session replaces the "
                         "old one; an overlapping busy heartbeat is cleared by a result; a late "
                         "busy heartbeat for a finished task is ignored (new)"],
            ["Concurrency", "Concurrent requests cannot overbook a worker or a camera; a cancelled "
                            "request keeps the worker slot until the computation ends"],
            ["Failures", "Failover to another worker with release of every reservation; wrong "
                         "frame, malformed answer and HTTP 500 are never reported as success; the "
                         "deadline bounds retries (504)"],
            ["Validation", "Oversized and invalid images, no compatible worker (503) versus busy "
                           "(429), static worker unavailable versus busy"],
            ["Benchmark", "Drops, HTTP errors and transport errors are counted in the denominator"],
        ],
        [2.2, 11],
        "Coverage of the automated tests.",
        bold_first=True,
    )  # fmt: skip
    b.p(
        "Ruff enforces lint and formatting rules. Beyond unit tests, "
        "<font name='Mono'>scripts/verify_cluster.py</font> starts a real manager and two simulated "
        "workers as separate processes, checks the round-robin sequence, runs a short benchmark for "
        "every policy, kills the fast worker and checks that the next frame is served by the "
        "survivor on the second attempt, then checks that the killed worker rejoins. Real YOLO11n "
        "inference was verified on CPU and GPU with the reference image "
        "<font name='Mono'>bus.jpg</font> (one bus and four persons detected through the manager), "
        "and the dashboard was checked in desktop and mobile layouts."
    )  # fmt: skip


def difficulties(b: Builder):
    b.h1("Difficulties encountered and solutions")
    b.p("The table below summarises the main difficulties, in the order in which we met them.")
    b.table(
        ["Difficulty", "Why it was hard", "Solution adopted"],
        [
            ["Heavy AI dependencies", "PyTorch with CUDA weighs several GB; iteration 1's GPU image "
             "reached 4.4 GB (9.7 GB for a newer CUDA). Ultralytics pulls the GUI build of OpenCV, "
             "which needs system graphics libraries in containers.",
             "Keep the model only where needed: optional dependency groups (camera, yolo, gpu); the "
             "manager and camera never import PyTorch. Iteration 1 exported the model to ONNX."],
            ["GPU access", "Docker needs the NVIDIA Container Toolkit; CUDA wheels must match the "
             "driver; NVML is missing on CPU machines.", "Run workers natively; NVML telemetry is "
             "optional and reported as unknown when absent, without blocking inference."],
            ["Camera access in browsers (iteration 1)", "Phones expose the camera only to HTTPS "
             "pages, which needs a certificate trusted by the phone on a LAN address.",
             "Caddy with a local CA whose root certificate is installed on the phone; iteration 2 "
             "uses a native camera client instead."],
            ["Double booking of a worker", "Two concurrent requests could pick the same free slot "
             "if the event loop yields between selection and reservation.",
             "Select and reserve in one synchronous step on a single event loop; tested with "
             "concurrent requests."],
            ["Thread safety of the model", "An Ultralytics model must not be called from several "
             "threads; running it on the event loop would block heartbeats.",
             "One dedicated inference thread per worker; the event loop stays responsive."],
            ["Cancelling GPU work", "A timed-out HTTP request cannot stop a running kernel; freeing "
             "the slot early would overbook the model.", "Shield the computation and release the "
             "slot only when it really completes; covered by a test."],
            ["Worker restarts", "A restarted worker reuses its ID; late completions of the old "
             "process could corrupt the new entry's counters.", "Session UUID per process; "
             "completions release the node object they reserved."],
            ["Timer resolution on Windows", "A timeout could wake slightly before the deadline, so "
             "a second clock reading misclassified deadline failures.", "Classify by the exhausted "
             "budget rather than by a second clock sample."],
            ["Measuring honestly", "Under overload, latency of <i>successful</i> requests improves "
             "as more requests are dropped; workers on one machine share CPU and memory.",
             "Report completion ratio with every latency; count every offered frame; pin processes "
             "to disjoint CPU cores; disclose the setup."],
            ["Cold-start bias and stale heartbeats", "Found only by experiment (Section 9.6): "
             "the fast worker was ignored or looked busy.", "Calibrated initial estimates; task "
             "sequence numbers in heartbeats and results."],
            ["LAN configuration", "Binding to 0.0.0.0 is not an address the manager can call; local "
             "firewalls block ports.", "Explicit --advertise-url (required with 0.0.0.0) and "
             "documented firewall rules."],
        ],
        [2.6, 5.2, 5.2],
        "Difficulties and how they were addressed.",
        bold_first=True,
    )  # fmt: skip
    b.p(
        "The most instructive difficulty was the stale-heartbeat race. Every unit test passed and "
        "the dashboard looked healthy; only the per-request CSV of a real run, showing blocks of "
        "frames sent to the slow worker exactly one heartbeat interval long, revealed it. It "
        "illustrates a classic distributed-systems problem, the staleness of state reported by a "
        "remote node, and the classic answer: attach a version number to state so that the "
        "receiver can order information coming from different channels."
    )  # fmt: skip


def facilities(b: Builder):
    b.h1("What made the work easier")
    b.bullets([
        "<b>Pretrained models.</b> Ultralytics provides pretrained YOLO checkpoints and a single "
        "<font name='Mono'>predict</font> call that runs on CPU or CUDA; no training or dataset was "
        "required, which let us focus on the networking problem.",
        "<b>FastAPI and Pydantic.</b> Typed request models gave validation, error messages and "
        "interactive API documentation for free; the shared schema module served as the protocol "
        "specification between the two team members.",
        "<b>Asyncio's single-threaded model.</b> Because the manager runs on one event loop, "
        "consistency of the registry comes from the absence of <font name='Mono'>await</font> in "
        "critical sections, without locks.",
        "<b>Mock transports and the simulated engine.</b> HTTPX's mock and ASGI transports let the "
        "tests exercise failure paths deterministically, and the simulated backend allowed "
        "development and orchestration benchmarks on any laptop without a GPU.",
        "<b>Iteration 1 as a foundation.</b> Image-safety rules, the latest-frame idea and the "
        "measurement mindset were reused directly.",
        "<b>Tooling.</b> uv resolved and locked a consistent environment across Windows and Linux; "
        "Ruff and pytest gave fast feedback; Git branches kept both iterations available.",
    ])  # fmt: skip


def limitations(b: Builder):
    b.h1("Limitations and future work")
    b.h2("Limitations")
    b.bullets([
        "<b>Single manager.</b> The manager is a single point of failure and relays every image, "
        "which costs one extra transfer (Section 9.5). Its state is in memory: in-flight requests "
        "and metrics are lost on restart (workers re-register automatically).",
        "<b>One slot per worker, no queue.</b> This guarantees freshness but wastes capacity when "
        "frames of several cameras collide, and makes throughput collapse when a worker's service "
        "time slightly exceeds the gap between arrivals (Sections 9.2 and 9.3). A one-frame queue, "
        "multi-slot workers or batching would smooth this and raise throughput on GPUs.",
        "<b>Heuristic cost model.</b> The 0.25 pressure weight and EWMA factor are fixed; the "
        "transport estimate includes HTTP overhead and is not a network RTT; there is no "
        "exploration once estimates are established.",
        "<b>Security.</b> Registration and inference are unauthenticated and in clear text; any "
        "host on the LAN could register a fake worker.",
        "<b>Experimental setup.</b> Both workers ran on one laptop (on disjoint cores, one on the "
        "GPU), not on separate machines; the network was the loopback interface, so the transport "
        "costs measured are lower bounds of a real LAN. Repetitions (3 × 30 s) are fewer than the "
        "5 × 60 s of the original plan.",
    ])  # fmt: skip
    b.h2("Future work")
    b.bullets([
        "Send the frame directly from the camera to the chosen worker (the manager only returns a "
        "ticket), removing the relay hop and the bandwidth bottleneck.",
        "Multi-slot GPU workers with micro-batching, as in iteration 1, and a cost model that "
        "accounts for queued work.",
        "Periodic exploration (e.g. a small probe share) and adaptive weights learned from "
        "measurements; adaptive frame rate per camera under overload.",
        "Manager replication with leader election, and persistence of the registry.",
        "Mutual TLS or signed registration tokens; restriction of advertised URLs.",
        "Evaluation on several physical machines over Wi-Fi and Ethernet, with injected network "
        "delay and loss, and partition experiments.",
    ])  # fmt: skip


def conclusion(b: Builder, r: dict):
    b.h1("Conclusion")
    b.p(
        "We designed, implemented and evaluated a collaborative edge system that distributes "
        "object detection over a dynamic pool of heterogeneous workers. Its design follows a few "
        "principles that proved sound in the experiments: keep the control plane simple and "
        "central, let workers announce themselves and their state, measure costs instead of "
        "assuming them, refuse work rather than queue it, and bound every retry by the frame's "
        f"deadline. {r['conclusion_results']}"
    )  # fmt: skip
    b.p(
        "The evaluation was also a development tool: it revealed two defects that no unit test had "
        "caught, a cold-start bias and a stale-state race, both now fixed and covered by tests. "
        "The main limits of the prototype, a single relaying manager, one slot per worker and no "
        "security, are clear next steps for turning it into a deployable system."
    )  # fmt: skip


def references(b: Builder):
    b.h1("References", numbered=False)
    refs = [
        "W. Shi, J. Cao, Q. Zhang, Y. Li, L. Xu. <i>Edge Computing: Vision and Challenges.</i> "
        "IEEE Internet of Things Journal 3(5), 2016.",
        "M. Satyanarayanan. <i>The Emergence of Edge Computing.</i> IEEE Computer 50(1), 2017.",
        "Y. Kang et al. <i>Neurosurgeon: Collaborative Intelligence Between the Cloud and Mobile "
        "Edge.</i> ASPLOS, 2017.",
        "J. Redmon, S. Divvala, R. Girshick, A. Farhadi. <i>You Only Look Once: Unified, Real-Time "
        "Object Detection.</i> CVPR, 2016.",
        "G. Jocher, J. Qiu. <i>Ultralytics YOLO11</i>, 2024. https://docs.ultralytics.com",
        "Ultralytics. <i>Thread-safe inference with YOLO models.</i> "
        "https://docs.ultralytics.com/guides/yolo-thread-safe-inference/",
        "FastAPI documentation, <i>Lifespan events.</i> "
        "https://fastapi.tiangolo.com/advanced/events/",
        "M. Mitzenmacher. <i>The Power of Two Choices in Randomized Load Balancing.</i> IEEE TPDS "
        "12(10), 2001.",
        "J. Dean, L. A. Barroso. <i>The Tail at Scale.</i> Communications of the ACM 56(2), 2013.",
    ]  # fmt: skip
    for i, ref in enumerate(refs, 1):
        b.story.append(Paragraph(ref, S["bullet"], bulletText=f"[{i}]"))


def appendix(b: Builder):
    b.h1("Appendix A — Reproducing the results", numbered=False)
    b.p("Installation (Python 3.11 or newer):")
    b.code("""
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\\Scripts\\Activate.ps1
pip install -e ".[dev,camera,yolo,gpu]"
python -m pytest -q && ruff check .
""")  # fmt: skip
    b.p("Heterogeneous experiment of Section 9 (Linux; drop the @CPUS suffixes elsewhere):")
    b.code("""
python -m benchmarks.matrix --name yolo11n-hetero --image bus640.jpg --model yolo11n.pt \\
    --worker cpu=cpu@12-15 --worker gpu=0@1-4 --manager-cpus 6-7 \\
    --policies static:cpu static:gpu round_robin resource_aware \\
    --cameras 1 2 4 8 --repeats 3 --duration 30 --fps 10 \\
    --fault-worker gpu --fault-cameras 4 --fault-duration 40 --fault-at 12 --restart-at 24
python -m benchmarks.matrix --name sim-w4 --synthetic --model simulated --simulated 4 \\
    --simulated-delay-ms 100 --cameras 8 --fps 5 --policies round_robin resource_aware
python docs/report/collect.py && python docs/report/build_report.py
""")  # fmt: skip
    b.p("Running the system on several machines (example addresses):")
    b.code("""
# manager (192.168.1.10)
python -m manager.main --host 0.0.0.0 --port 8000 --scheduler resource_aware
# each worker (here 192.168.1.20, with a GPU)
python -m worker.main --host 0.0.0.0 --port 8001 --worker-id gpu_a --device 0 \\
    --manager http://192.168.1.10:8000 --advertise-url http://192.168.1.20:8001
# camera
python -m camera.camera_client --url http://192.168.1.10:8000 --source 0 --model yolo11n.pt
""")  # fmt: skip
    b.p("Then open <font name='Mono'>http://192.168.1.10:8000</font> for the dashboard.")


def count_lines() -> dict:
    root = HERE.parents[1]
    out = {}
    for package in ("camera", "manager", "worker", "shared", "dashboard", "benchmarks", "tests",
                    "scripts"):  # fmt: skip
        total = 0
        for path in (root / package).rglob("*"):
            if (
                path.suffix in (".py", ".js", ".html", ".css", ".ps1")
                and "results" not in path.parts
            ):
                total += sum(
                    1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
                )
        out[package] = f"{total:,}"
    return out


def count_tests() -> int:
    import re

    root = HERE.parents[1] / "tests"
    count = 0
    for path in root.glob("test_*.py"):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(
            r"((?:@pytest\.mark\.parametrize\([^\n]*\n)?)(?:async )?def test_", text
        ):
            param = re.search(r"\[([^\]]*)\]", match.group(1)) if match.group(1) else None
            count += len(param.group(1).split(",")) if param else 1
    return count


def main():
    import results

    BUILD.mkdir(exist_ok=True)
    env = load("environment.json", {})
    r = results.summary_text()
    b = Builder()
    cover(b)
    abstract_and_toc(b, r)
    introduction(b)
    requirements(b)
    evolution(b)
    architecture(b)
    resource_management(b)
    technologies(b, env)
    implementation(b, count_lines())
    testing(b, count_tests())
    results.evaluation(b, env, BUILD)
    difficulties(b)
    facilities(b)
    limitations(b)
    conclusion(b, r)
    references(b)
    appendix(b)
    doc = Report(str(OUTPUT), title=f"{TITLE} — {SUBTITLE}", short_title=TITLE,
                 author=", ".join(AUTHORS), subject=COURSE)  # fmt: skip
    doc.multiBuild(b.story)
    print(OUTPUT)


if __name__ == "__main__":
    main()
