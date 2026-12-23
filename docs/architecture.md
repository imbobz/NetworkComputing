# Architecture and scheduling

The control plane is centralized; inference runs on independently registered workers.
The manager relays images in this first prototype. It never loads an AI model. Network
discovery means worker-initiated registration to a configured manager URL; there is no
LAN broadcast, multicast discovery, or peer-to-peer coordination.

## Request lifecycle

1. A camera continuously overwrites its single capture slot. Its sender takes the latest
   frame, resizes it, compresses it as JPEG, and sends one request.
2. The manager checks its per-camera admission gate and reads the bounded image payload.
3. It filters out expired/quarantined workers and workers with an incompatible model.
4. Selection and reservation run synchronously on the manager's single event loop,
   without yielding between them. Concurrent HTTP requests cannot reserve the same slot.
5. The manager dispatches to the selected worker with the remaining frame deadline.
6. The worker reserves its own slot before reading the payload. Decode and inference run
   on one dedicated executor thread, keeping health checks and heartbeats responsive.
7. The manager validates the returned task identity, updates timing estimates and metrics,
   releases the slot, and returns detections. The camera ignores an expired result.

There is no server task queue in this version. Admission control plus the camera's
replaceable capture slot prioritize freshness under saturation. Hence worker queue time
is zero by design. Frames already running are not preempted or migrated.

## Resource-aware cost

For an eligible worker `i`, the score is:

```text
pressure_i = max(memory_percent_i, compute_utilization_i) / 100
score_i = transport_ewma_i
          + inference_ewma_i * (1 + active_i) * (1 + 0.25 * pressure_i)
```

`compute_utilization` is CPU utilization for CPU workers, or measured GPU utilization
for GPU workers (unknown GPU utilization contributes zero; RAM pressure still applies).
`active` is `max(manager reservations, reported active tasks)` because these counts
refer to overlapping work. A successful result clears the overlapping busy heartbeat.
Each task carries a per-session sequence number (`task_seq`); a heartbeat reports the sequence
number of the task running when it was sampled (`active_task_seq`). A heartbeat sampled during
a task but delivered after that task's result is therefore recognised as stale and its busy
flag ignored; without this, an idle worker looked busy for up to one heartbeat interval.
All worker capacities are currently one, so candidates with active work are filtered out
before scoring. The `(1 + active)` term documents the extension to queued/multislot workers;
it does not imply that this implementation models such queues.

The inference and transport estimates use an exponentially weighted moving average:
`new = 0.25 * observed + 0.75 * previous`. The worker reports its own inference EWMA in
heartbeats; the manager also updates it after a successful dispatch. A YOLO worker measures
its initial estimate itself: after the warm-up prediction it times five predictions and
registers the median (`--initial-inference-ms` overrides it); simulations start at their
configured delay. There is no exploration policy, so these calibrated estimates matter: with
a common default, under light load the first worker could dominate until it was busy, even
when another worker was much faster.

`transport_overhead_ms = max(0, dispatch_time_ms - worker_time_ms)` includes upload,
download, HTTP parsing, serialization and framework overhead. It is an operational cost
estimate, **not an isolated network RTT or one-way network latency**. The score is a
heuristic rather than a calibrated prediction or optimality guarantee. The 0.25 pressure
weight is a fixed prototype parameter; evaluate it through ablation before claiming benefit.

Round robin skips occupied nodes and advances around the live compatible ring. Static
assignment never moves to another worker, even after a failure, preserving a meaningful
fixed-node baseline. These policies all share admission control and deadline handling.

## Failures and recovery

- Workers carry a new session UUID after each process restart. Retrying a registration
  for the same session preserves reservations; a restarted session replaces the old node.
  A late completion releases its original node object, not a new session's reservation.
- Heartbeat expiry is evaluated with the manager's monotonic clock. A missing heartbeat
  does not require a separate cleanup task; eligibility is recalculated on access.
- A failed dispatch quarantines the node immediately. A heartbeat does not remove this
  quarantine. The node is eligible again after cooldown if it has a fresh heartbeat.
- Connection errors, worker 429/5xx, malformed responses, and wrong task identities trigger
  bounded retries on a different worker. Invalid images return a client error.
- A request deadline bounds the total retry budget. One dispatch also has a configurable
  per-attempt timeout. HTTP retries can cause the same frame to be computed twice if a
  response is lost. Detection has no external side effects; the delivery guarantee is
  best effort, with possible duplicate computation, not exactly once.
- Cancelling an HTTP request cannot interrupt a running CPU/GPU kernel. The worker keeps
  its slot until the executor future completes; cancellation cannot overbook its model.
- Manager state and metric windows are in memory. Workers re-register after a manager
  restart, but running requests and previous metrics are lost. Manager replication and
  durable queues are outside this prototype.

## Timing and retention

Durations use local monotonic clocks, so reported stage durations do not require clock
synchronization. `manager_time_ms` includes retries after entering the handler;
`dispatch_time_ms` describes only the successful attempt. `worker_time_ms` includes image
read/decode and inference, starting after multipart parsing. `inference_time_ms` measures
the blocking model call including its preprocessing/postprocessing. Webcam
`capture_to_result_ms` additionally includes camera-side buffering/encoding and HTTP round
trip, but begins when OpenCV returns a frame rather than at sensor exposure.

The dashboard exposes recent detection metadata for up to 30 successful frames; manager
latency statistics cover the last 5,000 successful requests. Image bytes are not retained
after processing. The browser temporarily holds an uploaded image for its preview.

The trusted-LAN prototype has no authentication or registration verification, so workers'
advertised URLs and telemetry are trusted. Use a private deployment for experiments.
Before a broader deployment, add authenticated registration, access control, protected
transport, worker URL restrictions and manager state persistence.
