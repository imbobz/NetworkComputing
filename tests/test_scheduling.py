import time

import pytest

from manager.registry import Registry
from manager.scheduler import Scheduler
from shared.schemas import Heartbeat
from tests.conftest import registration


def test_round_robin_capacity_and_release():
    registry = Registry()
    a = registry.register(registration("a"))
    b = registry.register(registration("b"))
    scheduler = Scheduler(registry, "round_robin")
    assert scheduler.reserve(None, set()) is a
    assert scheduler.reserve(None, set()) is b
    assert scheduler.reserve(None, set()) is None
    registry.release(a)
    assert scheduler.reserve(None, set()) is a


def test_resource_aware_uses_observed_time_and_busy_capacity():
    registry = Registry()
    fast = registry.register(registration("fast", 80))
    slow = registry.register(registration("slow", 240))
    scheduler = Scheduler(registry, "resource_aware")
    assert scheduler.reserve(None, set()) is fast
    assert scheduler.reserve(None, set()) is slow
    registry.release(fast)
    fast.transport_ms = 500
    registry.release(slow)
    assert scheduler.reserve(None, set()) is slow


def test_static_does_not_silently_change_baseline_or_model():
    registry = Registry()
    registry.register(registration("a", model="model-a"))
    registry.register(registration("b", model="model-b"))
    scheduler = Scheduler(registry, "static", "a")
    assert scheduler.reserve("model-b", set()) is None
    assert scheduler.reserve("model-a", {"a"}) is None
    assert scheduler.reserve("model-a", set()).registration.worker_id == "a"


def test_stale_and_quarantined_nodes_are_not_scheduled():
    registry = Registry(ttl_seconds=6)
    node = registry.register(registration())
    scheduler = Scheduler(registry, "resource_aware")
    node.last_seen = time.monotonic() - 7
    assert scheduler.reserve(None, set()) is None
    node.last_seen = time.monotonic()
    registry.fail(node)
    assert scheduler.reserve(None, set()) is None
    node.unavailable_until = 0
    assert scheduler.reserve(None, set()) is node


def test_registration_retry_and_restart_preserve_inflight_accounting():
    registry = Registry()
    old = registry.register(registration())
    old.reserved = 1
    assert registry.register(registration()) is old
    assert old.reserved == 1
    new = registry.register(registration(session="session-2"))
    registry.release(old)
    assert new.reserved == 0
    with pytest.raises(KeyError):
        registry.heartbeat(
            Heartbeat(
                worker_id="a",
                session_id="session-1",
                cpu_percent=0,
                memory_percent=0,
                active_tasks=0,
            )
        )


def test_late_busy_heartbeat_for_a_finished_task_is_ignored():
    registry = Registry()
    node = registry.register(registration())

    def heartbeat(seq):
        registry.heartbeat(
            Heartbeat(
                worker_id="a",
                session_id="session-1",
                cpu_percent=0,
                memory_percent=0,
                active_tasks=1,
                active_task_seq=seq,
            )
        )

    registry.success(node, 100, 10, task_seq=5)
    heartbeat(5)  # sampled while task 5 ran, delivered after its result
    assert node.active == 0
    heartbeat(6)  # a newer task (e.g. a direct request) is genuinely running
    assert node.active == 1


def test_completed_request_clears_overlapping_busy_heartbeat():
    registry = Registry()
    node = registry.register(registration())
    node.reported_active = 1
    node.reserved = 1
    assert node.active == 1
    registry.success(node, 100, 10)
    registry.release(node)
    assert node.active == 0
