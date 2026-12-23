# Delivery roadmap for a two-student team

The implementation in this repository is a prototype to integrate and evaluate. The
final research deliverable still requires measurements on the team's actual devices.

| Week | Focus | Exit criterion |
| --- | --- | --- |
| 1 | Local YOLO setup and device selection | Actual checkpoint detects objects on a local image |
| 2 | Camera → worker HTTP path | Camera on a second device receives valid pixel-coordinate boxes |
| 3 | Manager integration and baseline | Two workers register and round-robin requests are observable |
| 4 | Resource-aware policy and recovery | Recorded load/failure experiment shows allocation and retry behavior |
| 5 | Performance study | Raw repeatable runs and plots for the experiment matrix |
| 6 | Integration, demonstration and report | Reproducible setup, limitations, results and live demonstration |

Suggested ownership: student 1 owns capture, client display, model/device integration and
worker performance; student 2 owns registration, scheduling, monitoring and benchmark
analysis. Both review `shared/schemas.py`, run cross-device integration, prepare the
dashboard demonstration, and write the final report.

Implemented: HTTP image offload, optional pretrained YOLO backend, auto-registration,
resource heartbeats, round-robin/static/resource-aware policies, admission control,
deadline-bounded failover, dashboard and measurement export.

Before final submission: demonstrate a real camera and two separate workers, compare
policies on recorded video, inject and measure a worker failure, record dependency and
hardware details, and write the experimental findings. Learned scheduling, true peer
discovery, multi-manager availability and automatic stream migration remain extensions.
