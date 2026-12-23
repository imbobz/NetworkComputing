"""Single-event-loop registry: selection + reservation never yield to other requests."""

import time
from dataclasses import dataclass

from shared.schemas import Heartbeat, WorkerRegistration


@dataclass
class Node:
    registration: WorkerRegistration
    last_seen: float
    inference_ms: float
    transport_ms: float = 0
    reserved: int = 0
    reported_active: int = 0
    cpu_percent: float = 0
    memory_percent: float = 0
    gpu_percent: float | None = None
    gpu_memory_percent: float | None = None
    unavailable_until: float = 0
    completed: int = 0
    failures: int = 0
    # Highest worker task sequence number whose result the manager has received.
    last_result_seq: int = 0

    @property
    def active(self) -> int:
        # The heartbeat and manager reservation describe overlapping work.
        return max(self.reserved, self.reported_active)


class Registry:
    def __init__(self, ttl_seconds: float = 6, cooldown_seconds: float = 3):
        self.ttl = ttl_seconds
        self.cooldown = cooldown_seconds
        self.nodes: dict[str, Node] = {}

    def register(self, registration: WorkerRegistration) -> Node:
        now = time.monotonic()
        previous = self.nodes.get(registration.worker_id)
        if previous and previous.registration.session_id == registration.session_id:
            if previous.registration != registration:
                raise ValueError("Registration changed: restart the worker with a new session")
            previous.last_seen = now
            return previous
        node = Node(registration, now, registration.initial_inference_ms)
        self.nodes[registration.worker_id] = node
        return node

    def heartbeat(self, heartbeat: Heartbeat) -> None:
        node = self.nodes.get(heartbeat.worker_id)
        if not node or node.registration.session_id != heartbeat.session_id:
            raise KeyError("Worker session is not registered")
        node.last_seen = time.monotonic()
        # A heartbeat sampled while a task was running can arrive after that task's result:
        # it would mark an idle worker busy until the next heartbeat. Ignore such reports.
        stale = (
            heartbeat.active_task_seq is not None
            and heartbeat.active_task_seq <= node.last_result_seq
        )
        node.reported_active = 0 if stale else heartbeat.active_tasks
        node.cpu_percent = heartbeat.cpu_percent
        node.memory_percent = heartbeat.memory_percent
        node.gpu_percent = heartbeat.gpu_percent
        node.gpu_memory_percent = heartbeat.gpu_memory_percent
        if heartbeat.inference_ewma_ms is not None:
            node.inference_ms = heartbeat.inference_ewma_ms

    def online(self, node: Node) -> bool:
        now = time.monotonic()
        return now - node.last_seen < self.ttl and now >= node.unavailable_until

    def compatible(self, model: str | None) -> list[Node]:
        return [
            node
            for node in self.nodes.values()
            if self.online(node) and (model is None or node.registration.model == model)
        ]

    def release(self, node: Node) -> None:
        node.reserved -= 1
        assert node.reserved >= 0

    def fail(self, node: Node) -> None:
        node.failures += 1
        node.unavailable_until = time.monotonic() + self.cooldown

    def success(
        self, node: Node, inference_ms: float, transport_ms: float, task_seq: int = 0
    ) -> None:
        node.completed += 1
        node.last_result_seq = max(node.last_result_seq, task_seq)
        node.reported_active = 0
        node.last_seen = time.monotonic()
        node.inference_ms = 0.25 * inference_ms + 0.75 * node.inference_ms
        node.transport_ms = 0.25 * transport_ms + 0.75 * node.transport_ms

    def snapshot(self) -> list[dict]:
        now = time.monotonic()
        return [
            {
                **node.registration.model_dump(mode="json"),
                "online": self.online(node),
                "heartbeat_age_seconds": round(now - node.last_seen, 2),
                "active_tasks": node.active,
                "cpu_percent": node.cpu_percent,
                "memory_percent": node.memory_percent,
                "gpu_percent": node.gpu_percent,
                "gpu_memory_percent": node.gpu_memory_percent,
                "inference_ewma_ms": round(node.inference_ms, 2),
                "transport_ewma_ms": round(node.transport_ms, 2),
                "completed": node.completed,
                "failures": node.failures,
            }
            for node in self.nodes.values()
        ]
