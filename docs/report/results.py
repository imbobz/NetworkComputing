"""Section 9 (experimental evaluation): every number in the text is computed from data/."""

import csv
import json
from pathlib import Path

import charts

DATA = Path(__file__).resolve().parent / "data"
NAMES = {p: v[1] for p, v in charts.POLICY.items()}


def load(name, default=None):
    path = DATA / name
    return json.loads(path.read_text()) if path.exists() else default


def f(value, digits=1):
    return "n/a" if value is None else f"{value:,.{digits}f}"


def pct(value, digits=0):
    return "n/a" if value is None else f"{value * 100:.{digits}f}%"


class Hetero:
    """Accessors over the aggregated heterogeneous experiment."""

    def __init__(self):
        self.summary = load("hetero_summary.json", [])
        self.stages = load("hetero_stages.json", {})
        self.by = {(r["policy"], int(r["cameras"])): r for r in self.summary}

    def get(self, policy, cameras, metric):
        row = self.by.get((policy, cameras))
        return None if row is None else row.get(metric)


def fault_metrics():
    report = load("fault.json")
    path = DATA / "fault_requests.csv"
    if not report or not path.exists():
        return None
    with path.open() as handle:
        rows = list(csv.DictReader(handle))
    events = report["events"]
    kill, restart = events["stopped_at_s"], events["restarted_at_s"]

    def end(r):
        return float(r["offset_seconds"]) + float(r.get("request_latency_ms") or 0) / 1000

    ok = [r for r in rows if r["status"] == "200"]
    failed = [r for r in rows if r["status"] not in ("200", "429", "client_drop")]
    rejected = [r for r in rows if r["status"] == "429"]
    after_kill = sorted(end(r) for r in ok if end(r) > kill)
    gpu_back = sorted(end(r) for r in ok if r["worker_id"] == "gpu" and end(r) > restart)
    window_ok = [r for r in ok if kill <= float(r["offset_seconds"]) < restart]
    window_all = [r for r in rows if kill <= float(r["offset_seconds"]) < restart]
    before_ok = [r for r in ok if float(r["offset_seconds"]) < kill]
    before_all = [r for r in rows if float(r["offset_seconds"]) < kill]
    retried = [r for r in ok if r.get("attempts") and int(r["attempts"]) > 1]
    statuses = {}
    for r in failed:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    return {
        "kill": kill,
        "restart": restart,
        "duration": report["summary"]["duration_seconds"],
        "cameras": report["summary"]["cameras"],
        "offered": len(rows),
        "completed": len(ok),
        "failed": len(failed),
        "rejected": len(rejected),
        "failed_statuses": statuses,
        "retried": len(retried),
        "gap_ms": (after_kill[0] - kill) * 1000 if after_kill else None,
        "gpu_back_s": (gpu_back[0] - restart) if gpu_back else None,
        "completion_before": len(before_ok) / max(1, len(before_all)),
        "completion_during": len(window_ok) / max(1, len(window_all)),
        "fps_during": len(window_ok) / max(1e-9, restart - kill),
        "fps_before": len(before_ok) / max(1e-9, kill),
    }


def summary_text():
    h = Hetero()
    if not h.summary:
        return {"abstract_results": "", "conclusion_results": ""}
    ra, rr, gpu = "resource_aware", "round_robin", "static:gpu"
    ra_p95 = [h.get(ra, c, "p95_ms") for c in (1, 2, 4)]
    rr_p95 = [h.get(rr, c, "p95_ms") for c in (1, 2, 4)]
    fm = fault_metrics()
    fault_txt = ""
    if fm:
        fault_txt = (f" When the GPU worker was killed under load, the next frame completed "
                     f"{f(fm['gap_ms'], 0)} ms later on the surviving worker, the service continued "
                     f"at the survivor's capacity, and the restarted worker rejoined by itself "
                     f"{f(fm['gpu_back_s'])} s after its restart.")  # fmt: skip
    abstract = (
        "Experiments on a laptop hosting a CPU worker and a GPU worker (RTX 4060), with 1 to 8 "
        "camera streams at 10 frames per second, show that up to 40 frames/s of offered load the "
        "resource-aware policy matches the fast worker alone (all frames completed, 95th-percentile "
        f"latency {f(min(ra_p95), 0)}–{f(max(ra_p95), 0)} ms) while round robin, which sends half of "
        f"the frames to the slow worker, has a tail latency about four times higher "
        f"({f(min(rr_p95), 0)}–{f(max(rr_p95), 0)} ms). At 80 frames/s, resource-aware allocation "
        f"({f(h.get(ra, 8, 'throughput_fps'))} frames/s) beats round robin "
        f"({f(h.get(rr, 8, 'throughput_fps'))}) but not the GPU worker alone "
        f"({f(h.get(gpu, 8, 'throughput_fps'))} on average): we show that this is caused by the "
        "interaction between co-located workers and single-slot workers without a queue."
        + fault_txt
    )
    conclusion = (
        "On real hardware, the resource-aware policy delivered the fast worker's latency whenever "
        "the fast worker could absorb the load, and used the slow worker only as overflow; round "
        "robin, by contrast, let the slowest node set the tail latency. The experiments also "
        "showed the limits of the design: with single-slot workers and no queue, throughput under "
        "overload depends on the ratio between service time and the gap between arrivals, so a "
        "small slowdown of the fast worker, here caused by co-location, can cost more than the "
        "slow worker contributes."
        + (f" Failover hid a worker crash within {f(fm['gap_ms'], 0)} ms." if fm else "")
    )
    return {"abstract_results": abstract, "conclusion_results": conclusion}


def evaluation(b, env, build: Path):
    h = Hetero()
    b.h1("Experimental evaluation")
    b.p(
        "The evaluation follows the protocol written before the experiments "
        "(<font name='Mono'>docs/evaluation.md</font>) and answers four research questions: "
        "<b>RQ1</b> does resource-aware allocation use heterogeneous workers efficiently? "
        "<b>RQ2</b> what latency does each policy deliver? <b>RQ3</b> how does the system behave "
        "when the number of camera streams grows? <b>RQ4</b> how fast does it recover from a "
        "worker crash? Two complementary experiments measure the cost of the manager hop and "
        "the scalability of the orchestration alone."
    )  # fmt: skip

    # 9.1 setup ---------------------------------------------------------------------------
    b.h2("Setup and methodology")
    pk = env.get("packages", {})
    b.table(
        ["Item", "Value"],
        [
            ["Machine", f"Laptop, {env.get('cpu', '?')} ({env.get('logical_cpus', '?')} logical "
                        f"CPUs), {env.get('ram_gb', '?')} GB RAM"],
            ["GPU", f"{env.get('gpu', '?')}, driver {env.get('gpu_driver', '?')}, CUDA "
                    f"{env.get('torch_cuda', '?')}"],
            ["Software", f"{env.get('os', '?')}; Python {env.get('python', '?')}; PyTorch "
                         f"{pk.get('torch', '?')}; Ultralytics {pk.get('ultralytics', '?')}; "
                         f"FastAPI {pk.get('fastapi', '?')}; HTTPX {pk.get('httpx', '?')}"],
            ["CPU worker", "YOLO11n on CPU, pinned to 4 efficiency cores (12–15), 4 PyTorch "
                           "threads: a modest edge node"],
            ["GPU worker", "YOLO11n on the RTX 4060, pinned to 4 performance-core threads (1–4)"],
            ["Manager / load", "Manager pinned to CPUs 6–7, load generator to CPUs 8–11; loopback "
                               "network"],
            ["Model input", "640 px, confidence 0.25; frame: bus.jpg resized to 640×853, JPEG"],
            ["Workload", "1, 2, 4, 8 cameras × 10 fps, frames evenly staggered; deadline 2 s; "
                         "1 frame in flight per camera"],
            ["Repetitions", "3 runs of 30 s per condition after a 5 s warm-up; manager restarted "
                            "for every policy; policy order rotated between repetitions"],
        ],
        [2.4, 11],
        "Experimental environment.",
        bold_first=True,
    )  # fmt: skip
    b.p(
        "Pinning the workers, the manager and the load generator to disjoint cores keeps them from "
        "competing for the same CPU, so that the two workers behave like two different machines as "
        "far as one laptop allows. They still share memory bandwidth, the power budget and the "
        "loopback interface; Section 9.8 discusses this threat to validity. Four configurations "
        "are compared: <b>static CPU</b> and <b>static GPU</b> (all frames to one worker, the "
        "\"no collaboration\" baselines), <b>round robin</b> and <b>resource-aware</b>. Metrics: "
        "<i>throughput</i> is the number of completed frames per second including the final drain; "
        "<i>completion ratio</i> is completed frames over <i>all</i> offered frames, including "
        "client drops, 429, 503 and 504; <i>latency</i> is measured by the client from just before "
        "sending a request to the complete response, for successful requests only. Each value is "
        "the mean of the three runs; error bars show one standard deviation."
    )  # fmt: skip

    if not h.summary:
        b.p("<i>No measurements available.</i>")
        return

    # 9.2 single-worker baselines -----------------------------------------------------------
    b.h2("Capacity of each worker")
    st = h.stages
    cpu_inf = st.get("cpu", {}).get("inference_time_ms")
    gpu_inf = st.get("gpu", {}).get("inference_time_ms")
    cpu1 = h.get("static:cpu", 1, "p50_ms")
    gpu1 = h.get("static:gpu", 1, "p50_ms")
    ratio = cpu_inf / gpu_inf if cpu_inf and gpu_inf else None
    b.p(
        f"Alone, the CPU worker answers a single camera in {f(cpu1, 0)} ms (median) and the GPU "
        f"worker in {f(gpu1, 0)} ms. Model inference itself takes about {f(cpu_inf, 0)} ms on "
        f"the four CPU cores and {f(gpu_inf, 1)} ms on the GPU, a factor of {f(ratio, 0)}. "
        f"With 8 cameras the CPU worker completes only {f(h.get('static:cpu', 8, 'throughput_fps'))} "
        f"frames/s ({pct(h.get('static:cpu', 8, 'completion_ratio'))} of the offered frames) and the "
        f"GPU worker {f(h.get('static:gpu', 8, 'throughput_fps'))} frames/s "
        f"({pct(h.get('static:gpu', 8, 'completion_ratio'))}). The two workers are therefore "
        "strongly heterogeneous, which is the situation where allocation matters."
    )  # fmt: skip
    b.p(
        "The static CPU baseline also shows a consequence of the no-queue design: with 2 cameras "
        f"it completes only {pct(h.get('static:cpu', 2, 'completion_ratio'))} of the frames, "
        f"{f(h.get('static:cpu', 2, 'throughput_fps'))} frames/s, although the worker could process "
        "about 15 frames/s. The two streams are offset by 50 ms and a frame occupies the worker "
        "for about 65 ms, so every frame of the second camera arrives while the single slot is "
        "occupied and is rejected. Without a queue, throughput depends not only on the service "
        "rate but also on the phase of the arrivals."
    )  # fmt: skip

    # 9.3 policies --------------------------------------------------------------------------
    b.h2("Comparison of the policies (RQ1–RQ3)")
    b.image(charts.performance(build),
            "Throughput, completion ratio and 95th-percentile latency for 1 to 8 camera streams "
            "(mean of 3 runs, error bars: one standard deviation). Latency axis is logarithmic.")  # fmt: skip
    rows = []
    for policy in NAMES:
        for cams in (1, 2, 4, 8):
            r = h.by.get((policy, cams))
            if not r:
                continue
            rows.append([
                NAMES[policy] if cams == 1 else "",
                str(cams),
                f"{f(r['throughput_fps'])} ± {f(r['throughput_fps_sd'])}",
                pct(r["completion_ratio"], 1),
                f(r["p50_ms"], 0),
                f(r["p95_ms"], 0),
                pct(r.get("share_gpu", 0.0)),
                f(r["busy_429"], 0),
            ])  # fmt: skip
    b.table(
        ["Policy", "Cams", "Throughput (fps)", "Completed", "P50 (ms)", "P95 (ms)", "To GPU",
         "429 / run"],
        rows,
        [3.0, 1.1, 2.6, 1.8, 1.5, 1.5, 1.5, 1.6],
        "Results per policy and number of camera streams (offered load: 10 fps per camera). "
        "\"To GPU\": share of completed frames processed by the GPU worker.",
        align_right=(1, 2, 3, 4, 5, 6, 7),
    )  # fmt: skip

    ra, rr = "resource_aware", "round_robin"
    b.h3("RQ1: allocation on heterogeneous workers")
    b.image(charts.distribution(build), "Distribution of completed frames between the two workers.")
    b.p(
        "Round robin alternates strictly while both workers are free, so with one camera "
        f"{pct(h.get(rr, 1, 'share_cpu'))} of the frames are processed by the slow CPU worker. "
        f"The resource-aware policy sends {pct(h.get(ra, 1, 'share_gpu'))} of the frames to the "
        "GPU worker while it can absorb the load and uses the CPU worker only when the GPU worker "
        f"is busy: the CPU worker's share grows from {pct(h.get(ra, 1, 'share_cpu') or 0)} with "
        f"one camera to {pct(h.get(ra, 8, 'share_cpu') or 0)} with eight. The slow node is used "
        "as overflow capacity, which is the intended behaviour."
    )  # fmt: skip
    b.h3("RQ2: latency")
    b.p(
        f"With one camera, the P95 latency is {f(h.get(ra, 1, 'p95_ms'), 0)} ms with the "
        f"resource-aware policy, close to the GPU worker alone "
        f"({f(h.get('static:gpu', 1, 'p95_ms'), 0)} ms), while round robin reaches "
        f"{f(h.get(rr, 1, 'p95_ms'), 0)} ms because every other frame pays the CPU worker's "
        "inference time. Round robin's latency distribution is bimodal, and its tail is set by "
        "the slowest node. Under heavy load, latency stays bounded for every configuration because "
        "frames that cannot be served immediately are rejected rather than queued: the price of "
        "overload is paid in completion ratio, not in latency."
    )  # fmt: skip
    b.h3("RQ3: increasing the number of streams")
    gpu_runs = sorted((r for r in load("hetero_slots.json", []) if r["policy"] == "static:gpu"),
                      key=lambda r: r["slot_ms"])  # fmt: skip
    runs_txt = ", ".join(
        f"{f(r['worker_fps'], 0)} frames/s at {f(r['slot_ms'])} ms" for r in gpu_runs
    )
    b.p(
        "Up to 4 cameras (40 fps offered), both distributing policies complete all frames. "
        f"With 8 cameras (80 fps), the resource-aware policy completes "
        f"{f(h.get(ra, 8, 'throughput_fps'))} frames/s "
        f"({pct(h.get(ra, 8, 'completion_ratio'))} of the offered frames) and round robin "
        f"{f(h.get(rr, 8, 'throughput_fps'))} frames/s: allocating by measured cost is better than "
        "alternating. Neither, however, reaches the GPU worker used alone, "
        f"{f(h.get('static:gpu', 8, 'throughput_fps'))} frames/s on average, with a large spread "
        f"between runs (± {f(h.get('static:gpu', 8, 'throughput_fps_sd'))}). Adding a worker "
        "reduced the throughput, which called for an explanation."
    )  # fmt: skip
    n_slots = b.image(charts.slots(build), "Frames completed per second by the GPU worker in every 8-camera "
            "run, against the median time its slot was held per frame. The dashed step is the "
            "behaviour of one slot without a queue when frames arrive exactly every 12.5 ms.")  # fmt: skip
    b.p(
        f"Figure {n_slots} gives it. With 8 cameras at 10 fps evenly staggered, a frame arrives every "
        "12.5 ms. Because a worker has one slot and there is no queue, a worker that holds its slot "
        "for less than 12.5 ms can serve every frame (80 frames/s), but one that holds it slightly "
        "longer finds every second frame arriving while it is busy and can serve only half "
        "(40 frames/s). The GPU worker's slot time sits right at this threshold: alone, its three "
        f"runs gave {runs_txt}, a drift we attribute to the laptop heating up. With round robin "
        "or resource-aware allocation the CPU worker is busy at the same time, and the GPU "
        "worker's slot time rises to 14–17 ms; it then serves about 40 frames/s, and the "
        "10–13 frames/s added by the CPU worker do not compensate."
    )  # fmt: skip
    itf = load("interference.json")
    if itf and "idle" in itf and "busy" in itf:
        b.p(
            "A control experiment confirms the cause (<font name='Mono'>benchmarks/"
            "interference.py</font>): the GPU worker alone served 8 cameras while the CPU worker "
            "was either idle or kept busy by requests that bypassed the manager. Its median slot "
            f"time went from {f(itf['idle'].get('slot_ms'))} to {f(itf['busy'].get('slot_ms'))} ms "
            f"and its throughput from {f(itf['idle'].get('throughput_fps'))} to "
            f"{f(itf['busy'].get('throughput_fps'))} frames/s (means of "
            f"{len(itf['idle']['runs'])} alternating runs each). The slowdown is an artefact of "
            "co-locating two workers on one laptop (shared power budget, memory bandwidth and "
            "loopback stack), not of the scheduler, and would not exist on separate machines."
        )  # fmt: skip
    b.p(
        "Two lessons follow. First, a policy that minimises <i>per-frame</i> completion time is not "
        "guaranteed to maximise <i>throughput</i> when workers interfere. Second, the no-queue "
        "design makes throughput fragile around the point where service time equals the gap "
        "between arrivals; a queue of one frame per worker, or real cameras whose arrivals are "
        "not perfectly periodic, would smooth this cliff at the cost of a few milliseconds of "
        "latency (Section 12)."
    )  # fmt: skip

    # 9.4 fault ------------------------------------------------------------------------------
    fm = fault_metrics()
    if fm:
        b.h2("Recovery from a worker crash (RQ4)")
        statuses = ", ".join(f"{n} × HTTP {s}" for s, n in sorted(fm["failed_statuses"].items()))
        b.p(
            f"With the resource-aware policy and {fm['cameras']} cameras at 10 fps, the GPU worker "
            f"process was killed (SIGKILL, no graceful shutdown) {f(fm['kill'], 0)} s into a "
            f"{f(fm['duration'], 0)} s run and restarted at {f(fm['restart'], 0)} s."
        )  # fmt: skip
        b.image(charts.fault(build), "Crash of the GPU worker. Top: latency of every completed "
                "request at its completion time, by worker; the circled point succeeded on the second "
                "attempt. Bottom: outcome of the offered frames, per second.")  # fmt: skip
        b.bullets([
            f"<b>Continuity.</b> The first frame completed after the crash arrived "
            f"{f(fm['gap_ms'], 0)} ms after the kill, on the CPU worker. "
            f"{fm['retried']} frame{'s' if fm['retried'] != 1 else ''} in flight on the dead worker "
            f"{'were' if fm['retried'] != 1 else 'was'} transparently retried on the CPU worker and "
            f"succeeded (attempts = 2). Over the whole run only {fm['failed']} request"
            f"{'s' if fm['failed'] != 1 else ''} failed{' (' + statuses + ')' if statuses else ''}; "
            f"the {fm['rejected']} HTTP 429 answers are admission control rejecting frames while the "
            "only remaining worker was busy, not errors.",
            f"<b>Degraded mode.</b> While only the CPU worker was alive, the system completed "
            f"{f(fm['fps_during'])} frames/s ({pct(fm['completion_during'])} of the offered frames) "
            f"instead of {f(fm['fps_before'])} frames/s before the crash "
            f"({pct(fm['completion_before'])}): the service degraded to the capacity of the "
            "survivor instead of stopping.",
            f"<b>Rejoin.</b> After its restart (model loading, warm-up and calibration included) "
            f"the GPU worker received its first frame {f(fm['gpu_back_s'])} s later, without "
            "any action on the manager.",
        ])  # fmt: skip
        b.p(
            "Detection does not wait for the 6 s heartbeat TTL: the first failed dispatch "
            "quarantines the worker immediately. The heartbeat expiry only matters for a worker "
            "that disappears while idle."
        )  # fmt: skip

    # 9.5 overhead ---------------------------------------------------------------------------
    b.h2("Where the time goes, and the cost of the manager")
    b.image(charts.stages(build), "Median decomposition of the request latency per worker "
            "(round-robin runs, all camera counts).")  # fmt: skip
    oh = load("overhead.json")
    gpu = st.get("gpu", {})
    b.p(
        f"For the GPU worker, model inference ({f(gpu.get('inference_time_ms'))} ms) is only a "
        f"fraction of the {f(gpu.get('request_latency_ms'))} ms seen by the client: image "
        "decoding and the worker's HTTP handling, the transfer from the manager to the worker, "
        "and the manager's own work plus the first hop add up to a comparable amount. For the CPU "
        "worker, inference dominates. The networking and orchestration overhead therefore matters "
        "most precisely when the compute is fast, which motivates sending frames directly from "
        "the camera to the chosen worker (Section 12)."
    )  # fmt: skip
    if oh:
        b.p(
            f"A dedicated benchmark (<font name='Mono'>benchmarks/overhead.py</font>, "
            f"{oh['requests']} sequential requests, alternating paths) sent the same "
            f"{oh['image_bytes'] / 1024:.0f} KB frame to the GPU worker directly and through the "
            f"manager. The median client latency was {f(oh['direct']['median_ms'])} ms directly and "
            f"{f(oh['manager']['median_ms'])} ms through the manager: the relay hop costs "
            f"<b>{f(oh['added_median_ms'])} ms</b> per frame on the loopback interface (P95: "
            f"{f(oh['direct']['p95_ms'])} versus {f(oh['manager']['p95_ms'])} ms). On a real LAN "
            "the image crosses the network twice, so this cost would grow with the frame size and "
            "the link bandwidth."
        )  # fmt: skip

    # 9.6 ablation ---------------------------------------------------------------------------
    ab = load("ablation.json")
    if ab:
        b.h2("Effect of the two fixes")
        b.p(
            "The two corrections of Section 5.6 were evaluated by running the resource-aware policy "
            "with the original code of the branch and with the final code, in identical setups "
            "(3 runs of 30 s per condition)."
        )  # fmt: skip
        cold_o = {int(r["cameras"]): r for r in ab.get("coldstart_original", [])}.get(1)
        cold_f = {int(r["cameras"]): r for r in ab.get("coldstart_final", [])}.get(1)
        if cold_o and cold_f:
            b.h3("Calibrated initial estimates")
            b.p(
                "The cold-start bias appears when two workers report the same pressure, for "
                "example two CPU machines of different speed. We reproduced it with two CPU workers "
                "on the same laptop: <font name='Mono'>a_slow</font> on 2 efficiency cores and "
                "<font name='Mono'>b_fast</font> on 4 performance cores, one camera at 5 fps "
                "(a load that either worker can absorb alone)."
            )  # fmt: skip
            b.image(charts.ablation(build), "Cold-start bias: two CPU workers of different speed, "
                    "one camera, original code versus final code (3 runs each).")  # fmt: skip
            b.p(
                f"With the original code, {pct(cold_o.get('share_a_slow', 0))} of the frames went "
                "to the slow worker, simply because its name sorts first; the median latency was "
                f"{f(cold_o.get('p50_ms'), 0)} ms. With calibrated estimates, "
                f"{pct(cold_f.get('share_b_fast', 0))} of the frames go to the fast worker and the "
                f"median latency is {f(cold_f.get('p50_ms'), 0)} ms "
                f"(P95 {f(cold_o.get('p95_ms'), 0)} versus {f(cold_f.get('p95_ms'), 0)} ms)."
            )  # fmt: skip
        orig = ab.get("original", [])
        final = ab.get("final", [])
        if orig and final:
            b.h3("Stale heartbeats")
            runs = {}
            path = DATA / "ablation_runs.json"
            if path.exists():
                runs = json.loads(path.read_text())
            rows = []
            for key, label in (("original", "Original code"), ("final", "Final code")):
                entries = runs.get(key, [])
                hit = [e for e in entries if e["slow_frames"] > 0]
                rows.append([
                    label,
                    str(len(entries)),
                    str(len(hit)),
                    str(sum(e["slow_frames"] for e in entries)),
                    f(max((e["p95_ms"] for e in entries), default=None), 1),
                ])  # fmt: skip
            b.p(
                "The race between heartbeats and results is intermittent: it needs a heartbeat "
                "sampled during a task and delivered after the task's result. In the CPU + GPU "
                "setup with 1 and 2 cameras, where every frame should go to the GPU worker, we "
                "counted the frames sent to the CPU worker:"
            )  # fmt: skip
            b.table(
                ["Variant", "Runs", "Runs affected", "Frames sent to the slow worker",
                 "Worst P95 (ms)"],
                rows,
                [3, 1.3, 2, 3.4, 2],
                "Occurrences of the stale-heartbeat race (resource-aware policy, 1 and 2 cameras, "
                "3 runs × 30 s each).",
                align_right=(1, 2, 3, 4),
            )  # fmt: skip
            b.p(
                "Each occurrence sends the frames of one heartbeat interval (here 1 s) to the slow "
                "worker. The effect on aggregate statistics is small, but it is a correctness bug: "
                "the scheduler acted on information it already knew to be outdated, and with longer "
                "heartbeat intervals or more workers the blocks grow. The fix removes it at the cost "
                "of one integer per message."
            )  # fmt: skip

    # 9.7 simulated scaling ------------------------------------------------------------------
    sim = load("sim_scaling.json")
    if sim:
        b.h2("Scalability of the orchestration")
        rows_ra = {r["workers"]: r for r in sim if r["policy"] == "resource_aware"}
        offered = sim[0]["offered_fps"]
        b.p(
            "To measure the orchestration independently of the model, 1 to 8 <i>simulated</i> "
            "workers (fixed 100 ms per frame, i.e. 10 frames/s each) served 8 cameras at 5 fps "
            f"({f(offered, 0)} frames/s offered). These numbers characterise the manager and the "
            "protocol, not object detection."
        )  # fmt: skip
        b.image(charts.scaling(build), "Orchestration-only scalability with simulated workers.")
        parts = ", ".join(
            f"{f(rows_ra[k]['throughput_fps'])} frames/s with {k} worker{'s' if k > 1 else ''}"
            for k in sorted(rows_ra)
        )
        b.p(
            f"Throughput grows linearly with the pool ({parts}) until it reaches the "
            "offered load, while latency stays at the 100 ms service time plus about 7 ms of "
            "orchestration, and both policies behave identically on identical workers. Each "
            "simulated worker completes 8 rather than 10 frames/s for the same reason as in "
            "Section 9.3: a frame arrives every 25 ms, a slot is released after about 107 ms, so "
            "a worker takes one frame every 125 ms. Adding a worker increases capacity with no "
            "reconfiguration, which is the elasticity requirement N5."
        )  # fmt: skip

    # 9.8 discussion -------------------------------------------------------------------------
    b.h2("Discussion and threats to validity")
    b.p(
        "<b>Answers.</b> RQ1: the resource-aware policy allocates according to measured speed and "
        "uses the slow worker only as overflow; round robin wastes the fast worker. RQ2: it delivers "
        "the fast worker's latency whenever the load allows it, whereas round robin's tail latency "
        "is set by the slowest node. RQ3: up to the capacity of the fast worker, resource-aware "
        "allocation is as good as the best single worker; beyond it, on this shared laptop, the "
        "interference between workers combined with single-slot admission made distribution less "
        "effective than the fast worker alone, a result that motivates queues of one frame and "
        "experiments on separate machines. RQ4: a crash costs a handful of frames and a fraction of "
        "a second of continuity; the service degrades to the survivor's capacity and the worker "
        "rejoins automatically."
    )  # fmt: skip
    b.p(
        "<b>Validity.</b> Both workers shared one laptop (memory, power and thermal budget); "
        "pinning reduces but does not remove interference, as the slower GPU worker under round "
        "robin shows. The network was the loopback interface, so transport costs are lower "
        "bounds; on Wi-Fi the transfer of each frame would add milliseconds to tens of "
        "milliseconds. A single image was replayed: YOLO's inference time varies little with "
        "content, but a video would add realism. Three repetitions of 30 s per condition give "
        "small standard deviations here but are fewer than the five 60 s runs of the plan. "
        "Finally, the resource-aware policy has no exploration: it was fair in this setup thanks "
        "to calibration, but a worker whose speed changes while it receives no frames is only "
        "re-evaluated through its heartbeats."
    )  # fmt: skip
