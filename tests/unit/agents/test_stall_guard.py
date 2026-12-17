import json

from artemis.agents.validator.stall_guard import (
    STALL_GUARD_TAG,
    validate_wait_for_delay,
)
from artemis.graph.state import State


def _state(goal: str, last_action: str | None) -> State:
    decisions = (
        json.dumps([{"action": last_action, "time_in_ms": 15000}])
        if last_action
        else None
    )
    return State(initial_goal=goal, structured_decisions=decisions)


def test_stall_guard_blocks_consecutive_waits():
    goal = f"吃满任务。{STALL_GUARD_TAG}"
    err = validate_wait_for_delay(_state(goal, "wait_for_delay"), 15_000)
    assert err is not None
    assert "连续" in err


def test_stall_guard_allows_wait_after_swipe():
    goal = f"吃满任务。{STALL_GUARD_TAG}"
    assert validate_wait_for_delay(_state(goal, "swipe"), 15_000) is None


def test_stall_guard_off_without_tag():
    assert validate_wait_for_delay(_state("普通 goal", "wait_for_delay"), 15_000) is None