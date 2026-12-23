# Experimental evaluation protocol

The prototype enables experiments; it does not establish that resource-aware scheduling
outperforms the baselines. Synthetic-delay results measure orchestration only and must
be reported separately from actual YOLO inference on real machines.

## Research questions

| Question | Comparison | Measurements |
| --- | --- | --- |
| RQ1: efficient allocation on heterogeneous nodes | Fixed vs round robin vs resource aware | Per-worker distribution, throughput, CPU/GPU/RAM |
| RQ2: response latency | Same replay and worker configuration for each policy | Mean/P50/P95 request latency plus completion ratio |
| RQ3: scalability | 1, 2, 4, 8 camera streams at a fixed FPS each | Offered/achieved FPS, client drops, 429s, deadline failures |
| RQ4: fault recovery | Kill a worker during a steady workload | Dispatch failures, successful retries, time to next completed frame |

## Controlled setup

1. Record CPU/GPU models, RAM, OS, Python/dependency versions, power settings, network
   link type, model checkpoint, device, input size, confidence threshold, and worker count.
2. Use the same model, image sequence, image size, JPEG quality, offered FPS, deadlines,
   retry budget, heartbeat interval/TTL, and camera count across policies. Keep traffic
   and other workloads stable. Only vary a factor intentionally.
3. Warm up each YOLO worker. Its initialization already runs one warm-up prediction and
   five timed calibration predictions (its initial cost estimate); run a separate untimed
   warm-up replay as well. If you override initial inference estimates, calibrate them
   without including warm-up measurements in the reported run.
4. Restart the manager between policies, wait for all workers to register, then start a
   new output directory. The scheduler is fixed at startup. For example, use
   `python -m manager.main --scheduler round_robin`, `--scheduler resource_aware`, or
   `--scheduler static --static-worker worker_a`.
5. Run each condition at least five times for at least 60 seconds of offered load.
   Alternate policy order to reduce thermal/time-order effects. Preserve raw outputs.
6. Report variation across runs, not only a pooled average. Disclose unsuccessful runs,
   dropped frames and timeouts. Quantiles computed from successful requests alone can
   look better when more slow requests are dropped.

## Example matrix

```powershell
python -m benchmarks.benchmark --video "C:\data\scene.mp4" --model yolo11n.pt --cameras 1 --fps 5 --duration 60 --output benchmarks/results/rr-c1-r1
```

Repeat for cameras `1, 2, 4, 8`, policies `static, round_robin, resource_aware`, and repeat
indices `1..5`. Use a small homogeneous configuration first, then CPU vs GPU or two
different CPU machines. For a static baseline, report which node was chosen; optionally
run both fastest-node and slowest-node baselines.

The load generator preloads up to `--video-frames` frames (default 120), cycles those
frames at the selected FPS, and staggers camera start offsets deterministically. It keeps
at most one request per camera. A tick while a request is pending is a `client_drop`.
Consequently this is an offered-frame workload with bounded concurrency, not an
unbounded open-loop request queue. Increase camera count to increase request concurrency.

## Metrics and artifacts

- **Successful request latency:** client time immediately before sending the request until
  the complete response. Replay input is already encoded; this excludes camera capture
  and JPEG encoding. Webcam logs separately report capture-to-result time.
- **Completion ratio:** completed frames divided by every offered frame, including client
  drops. CSV statuses retain 429 busy, 503 unavailable/failure, 504 deadline, and transport errors.
- **Throughput:** successful frames divided by elapsed measurement time including final
  request drain and resource sampling. Use the same definition in every comparison.
- **Inference time:** worker model call, including YOLO preprocessing/postprocessing.
- **Queue time:** no worker queue in this implementation. Work exceeding capacity is
  rejected/dropped; do not report a fictitious queue measurement.
- **Transport estimate:** successful dispatch time less worker handler time. It includes
  HTTP/framework overhead; an independent network benchmark is needed to isolate network RTT.
- **Utilization:** CPU/RAM/GPU snapshots in `resources.json`. These are system-level
  percentages, not per-model CPU attribution. Shared-machine simulations share these resources.
- **Recovery:** record an explicit failure injection timestamp. Find the first completed
  request on a surviving worker after that timestamp using `offset_seconds` plus
  `request_latency_ms`. Report whether requests were already completing on other workers;
  under continuing traffic, this metric is service continuity rather than full recovery.

## Fault experiment

Start at least two workers and a 60-second replay. At 20 seconds, stop one worker process.
Record the exact stop time relative to the benchmark start. Do not stop the manager.
Use CSV rows and the sampled fleet to distinguish immediate dispatch failure/cooldown
from heartbeat expiry. Compare loss and availability before, during and after the failure.
Restart the worker and record when it becomes eligible again. Resource snapshots are
sampled about once per second, so recovery measured from them has approximately one-second
resolution; request rows provide finer completion times.

For a delayed or partitioned worker, also vary `--request-timeout` and `--deadline-ms`:
a timeout that consumes the entire deadline leaves no budget for failover.

## Limits to discuss

The manager is a single point of failure and relays all images. Capacity is one per worker;
no batching, model partitioning, adaptive FPS controller, or learned scheduler is implemented.
The scheduling heuristic uses noisy telemetry and EWMA timings. Low-load runs may favor
one initially fast node without probing the others. Workers sharing a physical machine
do not demonstrate distributed hardware speedup. Model accuracy is inherited from the
pretrained checkpoint and is not evaluated by a synthetic benchmark. Experiments should
identify both improvements and regressions rather than assume a universal benefit.
