"""Capacity-aware admission shared by all policies; no unbounded server queue."""

from manager.registry import Node, Registry
from shared.schemas import SchedulerName


def estimated_completion_ms(node: Node) -> float:
    utilization = node.gpu_percent if node.registration.device != "cpu" else node.cpu_percent
    pressure = max(node.memory_percent, utilization or 0) / 100
    return node.transport_ms + node.inference_ms * (1 + node.active) * (1 + 0.25 * pressure)


class Scheduler:
    def __init__(self, registry: Registry, policy: SchedulerName, static_worker: str | None = None):
        self.registry = registry
        self.policy = policy
        self.static_worker = static_worker
        self.cursor = 0

    def candidates(self, model: str | None) -> list[Node]:
        nodes = sorted(self.registry.compatible(model), key=lambda n: n.registration.worker_id)
        if self.policy == "static":
            nodes = [n for n in nodes if n.registration.worker_id == self.static_worker]
        return nodes

    def reserve(self, model: str | None, excluded: set[str]) -> Node | None:
        nodes = self.candidates(model)
        eligible = [
            n
            for n in nodes
            if n.registration.worker_id not in excluded and n.active < n.registration.capacity
        ]
        if not eligible:
            return None
        if self.policy == "resource_aware":
            node = min(eligible, key=estimated_completion_ms)
        elif self.policy == "round_robin":
            # Walk the full live ring so a busy node does not skew the cursor.
            node = next(
                nodes[(self.cursor + i) % len(nodes)]
                for i in range(len(nodes))
                if nodes[(self.cursor + i) % len(nodes)] in eligible
            )
            self.cursor = (nodes.index(node) + 1) % len(nodes)
        else:
            node = eligible[0]
        node.reserved += 1
        return node
