# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Goal-tagged guardrails against consecutive idle waits (coin-farm eat-full goals)."""

from __future__ import annotations

import json

from artemis.graph.state import State

STALL_GUARD_TAG = "【防呆等/防死循环硬性规则】"
_MAX_WAIT_MS = 15_000


def stall_guard_enabled(goal: str | None) -> bool:
    if not goal:
        return False
    return STALL_GUARD_TAG in goal or "禁止连续2次以上动作全是 wait_for_delay" in goal


def _last_action_name(state: State) -> str | None:
    raw = getattr(state, "structured_decisions", None)
    if not raw:
        return None
    try:
        actions = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(actions, list) or not actions:
        return None
    last = actions[-1]
    if not isinstance(last, dict):
        return None
    return last.get("action")


def validate_wait_for_delay(state: State, time_in_ms: int) -> str | None:
    """Returns a user/operator-facing error string when the wait must be blocked."""
    goal = getattr(state, "initial_goal", "") or ""
    if not stall_guard_enabled(goal):
        return None

    try:
        ms = int(time_in_ms)
    except (TypeError, ValueError):
        ms = 0

    if ms > _MAX_WAIT_MS:
        return (
            f"Error: wait_for_delay 不得超过 {_MAX_WAIT_MS}ms。"
            "禁止用长等待刷倒计时。请先 swipe 或 click 看界面是否有变化，"
            "或返回金币中心做激励广告/逛街/档位；仍无进展则在 task_plan 标 [!] 跳过。"
        )

    if _last_action_name(state) == "wait_for_delay":
        return (
            "Error: 禁止连续两次 wait_for_delay（防傻等/死循环）。"
            "本步必须先 swipe 或 click 试探（例如轻滑列表、点返回回任务中心看别的可领项），"
            "对比截图确认倒计时/按钮是否变化；无进展则标 [!] 跳过该子项，禁止再空等。"
        )

    return None