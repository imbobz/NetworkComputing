"""Matplotlib figures of the report (PNG, 300 dpi), from docs/report/data."""

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from layout import find_font  # noqa: E402
from matplotlib import font_manager  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"

# Validated categorical order (blue, orange, aqua, yellow); colour follows the policy.
POLICY = {
    "static:cpu": ("#f2a600", "Static (CPU worker)", "s"),
    "static:gpu": ("#00b894", "Static (GPU worker)", "D"),
    "round_robin": ("#f47230", "Round robin", "^"),
    "resource_aware": ("#257de0", "Resource-aware", "o"),
}
WORKER = {"cpu": "#f2a600", "gpu": "#00b894"}
TEXT, MUTED, GRID = "#1d2733", "#5b6773", "#e3e7eb"

for filename in ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf"):
    path = find_font(filename)
    if path:
        font_manager.fontManager.addfont(str(path))
plt.rcParams.update({
    "font.family": ["Noto Sans", "DejaVu Sans"],
    "font.size": 8.5,
    "axes.edgecolor": "#9aa5b1",
    "axes.labelcolor": TEXT,
    "axes.titlesize": 9,
    "axes.titleweight": "bold",
    "axes.titlecolor": TEXT,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.6,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "legend.frameon": False,
    "savefig.dpi": 300,
})  # fmt: skip


def _log_ms(ax, ticks=(10, 20, 50, 100, 200, 500, 1000)):
    """Logarithmic latency axis labelled with plain numbers."""
    from matplotlib.ticker import FixedLocator, NullLocator

    ax.set_yscale("log")
    low, high = ax.get_ylim()
    shown = [t for t in ticks if low * 0.8 <= t <= high * 1.25] or list(ticks[:2])
    ax.set_ylim(min(low, shown[0] * 0.9), max(high, shown[-1] * 1.1))
    ax.yaxis.set_major_locator(FixedLocator(shown))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.set_yticklabels([str(t) for t in shown])


def _load(name):
    return json.loads((DATA / name).read_text())


def _save(fig, out: Path) -> Path:
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def _series(summary, policy, metric):
    rows = sorted((r for r in summary if r["policy"] == policy), key=lambda r: int(r["cameras"]))
    xs = [int(r["cameras"]) for r in rows]
    return xs, [r[metric] for r in rows], [r[metric + "_sd"] for r in rows], rows


def _policy_lines(ax, summary, metric, scale=1.0, label_end=True):
    for policy, (color, name, marker) in POLICY.items():
        xs, ys, sds, _ = _series(summary, policy, metric)
        if not xs:
            continue
        ys = [y * scale for y in ys]
        sds = [s * scale for s in sds]
        ax.errorbar(xs, ys, yerr=sds, color=color, marker=marker, markersize=4.5, linewidth=1.6,
                    capsize=2.5, elinewidth=0.8, label=name)  # fmt: skip
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 2, 4, 8], ["1", "2", "4", "8"])
    ax.set_xlabel("Concurrent camera streams (10 fps each)")


def performance(out_dir: Path) -> Path:
    summary = _load("hetero_summary.json")
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.55))
    ax = axes[0]
    ax.plot([1, 8], [10, 80], color="#b8c1ca", linewidth=1, linestyle="--", zorder=0)
    ax.text(2.6, 34, "offered load", color=MUTED, fontsize=7, rotation=37, ha="center")
    _policy_lines(ax, summary, "throughput_fps")
    ax.set_title("Throughput")
    ax.set_ylabel("Completed frames / s")
    ax = axes[1]
    _policy_lines(ax, summary, "completion_ratio", 100)
    ax.set_title("Completion ratio")
    ax.set_ylabel("Offered frames completed (%)")
    ax.set_ylim(0, 105)
    ax = axes[2]
    _policy_lines(ax, summary, "p95_ms")
    ax.set_title("Tail latency (P95)")
    ax.set_ylabel("Request latency (ms)")
    _log_ms(ax)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=4, bbox_to_anchor=(0.5, -0.07))
    return _save(fig, out_dir / "fig_performance.png")


def distribution(out_dir: Path) -> Path:
    summary = _load("hetero_summary.json")
    policies = ["round_robin", "resource_aware"]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.1), sharey=True)
    for ax, policy in zip(axes, policies, strict=True):
        xs, gpu, _, _ = _series(summary, policy, "share_gpu")
        _, cpu, _, _ = _series(summary, policy, "share_cpu")
        labels = [str(x) for x in xs]
        ax.barh(labels, [g * 100 for g in gpu], color=WORKER["gpu"], height=0.6,
                edgecolor="white", linewidth=1.5, label="GPU worker")  # fmt: skip
        ax.barh(labels, [c * 100 for c in cpu], left=[g * 100 for g in gpu], color=WORKER["cpu"],
                height=0.6, edgecolor="white", linewidth=1.5, label="CPU worker")  # fmt: skip
        for i, (g, c) in enumerate(zip(gpu, cpu, strict=True)):
            ax.text(g * 50, i, f"{g * 100:.0f}%", ha="center", va="center", fontsize=7, color=TEXT)
            if c > 0.06:
                ax.text(g * 100 + c * 50, i, f"{c * 100:.0f}%", ha="center", va="center",
                        fontsize=7, color=TEXT)  # fmt: skip
        ax.set_title(POLICY[policy][1])
        ax.set_xlim(0, 100)
        ax.set_xlabel("Share of completed frames (%)")
        ax.grid(axis="y", visible=False)
    axes[0].set_ylabel("Camera streams")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.1))
    return _save(fig, out_dir / "fig_distribution.png")


def fault(out_dir: Path) -> Path:
    report = _load("fault.json")
    with (DATA / "fault_requests.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    events = report["events"]

    def end(r):
        return float(r["offset_seconds"]) + float(r.get("request_latency_ms") or 0) / 1000

    fig, (top, bottom) = plt.subplots(2, 1, figsize=(7.2, 3.6), sharex=True,
                                      gridspec_kw={"height_ratios": [1.5, 1]})  # fmt: skip
    done = [r for r in rows if r["status"] == "200"]
    for worker, color in WORKER.items():
        pts = [r for r in done if r["worker_id"] == worker]
        top.scatter(
            [end(r) for r in pts],
            [float(r["request_latency_ms"]) for r in pts],
            s=7,
            color=color,
            label=f"completed on the {worker.upper()} worker",
            linewidths=0,
        )
    retried = [r for r in done if r["attempts"] and int(r["attempts"]) > 1]
    if retried:
        top.scatter([end(r) for r in retried], [float(r["request_latency_ms"]) for r in retried],
                    s=60, facecolors="none", edgecolors=TEXT, linewidths=1,
                    label="succeeded on the 2nd attempt")  # fmt: skip
    _log_ms(top)
    top.set_ylabel("Latency (ms)")
    top.legend(loc="lower center", ncol=3, bbox_to_anchor=(0.5, 1.0), fontsize=7.2)

    # Outcomes per second (by request start time).
    seconds = int(report["summary"]["duration_seconds"])
    cats = [
        ("GPU", lambda r: r["status"] == "200" and r["worker_id"] == "gpu", WORKER["gpu"]),
        ("CPU", lambda r: r["status"] == "200" and r["worker_id"] == "cpu", WORKER["cpu"]),
        ("rejected: all workers busy (429)", lambda r: r["status"] == "429", "#c3cad1"),
        ("failed (503 / 504 / error)", lambda r: r["status"] not in ("200", "429", "client_drop"),
         "#d8383a"),
    ]  # fmt: skip
    base = [0] * seconds
    for name, pred, color in cats:
        counts = [0] * seconds
        for r in rows:
            sec = int(float(r["offset_seconds"]))
            if sec < seconds and pred(r):
                counts[sec] += 1
        label = f"completed on {name}" if name in ("GPU", "CPU") else name
        bottom.bar(range(seconds), counts, bottom=base, width=0.85, align="edge", color=color,
                   label=label, linewidth=0)  # fmt: skip
        base = [a + b for a, b in zip(base, counts, strict=True)]
    bottom.set_ylabel("Frames / s")
    bottom.set_xlabel("Time since start of the run (s)")
    bottom.legend(loc="upper center", ncol=4, bbox_to_anchor=(0.5, -0.42), fontsize=7.2)
    bottom.grid(axis="x", visible=False)
    for ax in (top, bottom):
        for key in ("stopped_at_s", "restarted_at_s"):
            ax.axvline(events[key], color=TEXT, linestyle="--", linewidth=0.9)
    for key, text in (
        ("stopped_at_s", "GPU worker killed"),
        ("restarted_at_s", "GPU worker restarted"),
    ):
        top.text(events[key] + 0.3, 0.06, text, color=TEXT, fontsize=7, transform=top.get_xaxis_transform(),
                 bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})  # fmt: skip
    return _save(fig, out_dir / "fig_fault.png")


def ablation(out_dir: Path) -> Path:
    data = _load("ablation.json")
    variants = [("coldstart_original", "Original code", "#b8c1ca"),
                ("coldstart_final", "Calibrated estimates", "#257de0")]  # fmt: skip
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.1))
    panels = [
        (axes[0], "share_b_fast", "Frames sent to the fast worker (%)", 100, (0, 112)),
        (axes[1], "p50_ms", "Median request latency (ms)", 1, None),
    ]
    for ax, metric, title, scale, ylim in panels:
        for i, (key, _name, color) in enumerate(variants):
            row = (data.get(key) or [{}])[0]
            value = (row.get(metric) or 0) * scale
            sd = (row.get(metric + "_sd") or 0) * scale
            ax.bar(
                i, value, width=0.6, color=color, yerr=sd, capsize=3, error_kw={"elinewidth": 0.8}
            )
            ax.text(
                i, value + sd, f"{value:.0f}", ha="center", va="bottom", fontsize=7.5, color=TEXT
            )
        ax.set_xticks([0, 1], [v[1] for v in variants])
        ax.set_title(title)
        ax.grid(axis="x", visible=False)
        if ylim:
            ax.set_ylim(*ylim)
        else:
            ax.set_ylim(0, ax.get_ylim()[1] * 1.15)
    return _save(fig, out_dir / "fig_ablation.png")


def scaling(out_dir: Path) -> Path:
    data = _load("sim_scaling.json")
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.3))
    for policy in ("round_robin", "resource_aware"):
        color, name, marker = POLICY[policy]
        rows = sorted((r for r in data if r["policy"] == policy), key=lambda r: r["workers"])
        xs = [r["workers"] for r in rows]
        axes[0].errorbar(xs, [r["throughput_fps"] for r in rows],
                         yerr=[r["throughput_fps_sd"] for r in rows], color=color, marker=marker,
                         markersize=4.5, linewidth=1.6, capsize=2.5, label=name)  # fmt: skip
        axes[1].errorbar(xs, [r["p95_ms"] for r in rows], yerr=[r["p95_ms_sd"] for r in rows],
                         color=color, marker=marker, markersize=4.5, linewidth=1.6, capsize=2.5,
                         label=name)  # fmt: skip
    if data:
        offered = data[0]["offered_fps"]
        axes[0].plot([1, 8], [10, 80], color="#b8c1ca", linestyle="--", linewidth=1, zorder=0)
        axes[0].axhline(offered, color=MUTED, linestyle=":", linewidth=1)
        axes[0].text(
            1.05, offered + 1.5, f"offered load ({offered:.0f} fps)", color=MUTED, fontsize=7
        )
        axes[0].text(2.3, 27, "ideal: 10 fps / worker", color=MUTED, fontsize=7, rotation=38)
    for ax in axes:
        ax.set_xscale("log", base=2)
        ax.set_xticks([1, 2, 4, 8], ["1", "2", "4", "8"])
        ax.set_xlabel("Simulated workers (100 ms each)")
    axes[0].set_title("Throughput")
    axes[0].set_ylabel("Completed frames / s")
    axes[1].set_title("Tail latency (P95)")
    axes[1].set_ylabel("Request latency (ms)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, bbox_to_anchor=(0.5, -0.1))
    return _save(fig, out_dir / "fig_scaling.png")


def slots(out_dir: Path) -> Path:
    """GPU frames/s versus its median slot time, every 8-camera run."""
    data = _load("hetero_slots.json")
    fig, ax = plt.subplots(figsize=(7.2, 2.5))
    for policy in ("static:gpu", "round_robin", "resource_aware"):
        color, name, marker = POLICY[policy]
        pts = [r for r in data if r["policy"] == policy]
        ax.scatter(
            [r["slot_ms"] for r in pts],
            [r["worker_fps"] for r in pts],
            color=color,
            marker=marker,
            s=34,
            label=name,
            edgecolors="white",
            linewidths=0.8,
            zorder=3,
        )
    ax.step(
        [10, 12.5, 18.5],
        [80, 40, 40],
        where="post",
        color="#b8c1ca",
        linestyle="--",
        linewidth=1.2,
        zorder=1,
        label="model: periodic arrivals, one slot, no queue",
    )
    ax.axvline(12.5, color=MUTED, linestyle=":", linewidth=1)
    ax.text(
        12.6,
        83,
        "12.5 ms: gap between arrivals (8 cameras × 10 fps)",
        color=MUTED,
        fontsize=7,
        va="top",
    )
    ax.set_xlabel("Median time the GPU worker's slot is held per frame (ms)")
    ax.set_ylabel("Frames/s completed by the GPU")
    ax.set_ylim(30, 84)
    handles, labels = ax.get_legend_handles_labels()
    fig.tight_layout()
    fig.legend(
        handles, labels, loc="lower center", ncol=4, fontsize=7.2, bbox_to_anchor=(0.5, -0.08)
    )
    return _save(fig, out_dir / "fig_slots.png")


def stages(out_dir: Path) -> Path:
    data = _load("hetero_stages.json")
    order = [w for w in ("gpu", "cpu") if w in data]
    parts = [
        ("Model inference", lambda s: s["inference_time_ms"], "#257de0"),
        ("Decode + worker handler", lambda s: s["worker_time_ms"] - s["inference_time_ms"], "#00b894"),
        ("Transport and HTTP, manager to worker", lambda s: s["dispatch_time_ms"] - s["worker_time_ms"],
         "#f2a600"),
        ("Manager and camera-manager hop", lambda s: s["request_latency_ms"] - s["dispatch_time_ms"],
         "#f47230"),
    ]  # fmt: skip
    fig, ax = plt.subplots(figsize=(7.2, 2.0))
    for i, worker in enumerate(order):
        left = 0
        for name, fn, color in parts:
            value = max(0, fn(data[worker]))
            ax.barh(i, value, left=left, color=color, height=0.55, edgecolor="white", linewidth=1.5,
                    label=name if i == 0 else None)  # fmt: skip
            if value > 3:
                ax.text(left + value / 2, i, f"{value:.1f}", ha="center", va="center", fontsize=7,
                        color=TEXT)  # fmt: skip
            left += value
        ax.text(left + 0.8, i, f"{data[worker]['request_latency_ms']:.1f} ms", va="center",
                fontsize=7.5, color=TEXT, fontweight="bold")  # fmt: skip
    ax.set_yticks(range(len(order)), [f"{w.upper()} worker" for w in order])
    ax.set_xlabel("Median time per successful request (ms), round-robin runs")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower center", ncol=2, bbox_to_anchor=(0.5, 1.0), fontsize=7.2)
    return _save(fig, out_dir / "fig_stages.png")
