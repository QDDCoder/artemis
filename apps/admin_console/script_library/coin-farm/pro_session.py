#!/usr/bin/env python3
"""晨间/晚间 pro：会话前后 OCR 记账 + 派发 Artemis goal。

用法: pro_session.py <morning|evening> <douyin|baidu|toutiao>
"""
from __future__ import annotations

import sys

import core
from artemis_dispatch import dispatch_accepted, dispatch_goal, wait_device_idle
from eat_full_goals import EVENING_EAT_FULL_BY_AUTOMATION_ID, MORNING_SIGN_BY_AUTOMATION_ID
from session_revenue import record_boundary

WAIT_SECONDS = {
    "morning": 3700,
    "evening": 3700,
}

AUTOMATION_FOR = {
    ("morning", "douyin"): "auto_c4morn_b030134a",
    ("morning", "baidu"): "auto_c4morn_6b670b95",
    ("morning", "toutiao"): "auto_c4morn_17d4aac8",
    ("evening", "douyin"): "auto_b030134a4b3c",
    ("evening", "baidu"): "auto_6b670b95032e",
    ("evening", "toutiao"): "auto_17d4aac81f86",
}

PHASE = {"morning": "morning_block", "evening": "evening_block"}


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: pro_session.py <morning|evening> <app>")
        return 2
    period = sys.argv[1].strip().lower()
    app = sys.argv[2].strip().lower()
    if period not in PHASE or app not in core.CFG.get("apps", {}):
        return core.emit(
            {"tool": "pro_session", "result": "bad_args", "period": period, "app": app},
            core.GENERIC,
        )
    key = (period, app)
    aid = AUTOMATION_FOR.get(key)
    if not aid:
        return core.emit({"tool": "pro_session", "result": "unknown_mapping"}, core.GENERIC)

    goals = MORNING_SIGN_BY_AUTOMATION_ID if period == "morning" else EVENING_EAT_FULL_BY_AUTOMATION_ID
    goal = goals[aid]
    phase = PHASE[period]
    s = core.serial(core.CFG)

    try:
        lease = core.DeviceLease(f"pro_session:{period}:{app}")
        lease.__enter__()
    except core.LeaseBusy as e:
        return core.emit({"tool": "pro_session", "result": "busy", "note": str(e)}, core.BUSY)

    try:
        ok, note, _ = core.ensure_ready(s, core.CFG)
        if not ok:
            return core.emit({"tool": "pro_session", "result": note}, core.NO_DEVICE, core.RUN_LOG)
        record_boundary(period, app, phase, when="start")
        resp = dispatch_goal(goal, profile="pro", serial=s)
        idle = wait_device_idle(timeout_seconds=float(WAIT_SECONDS[period]))
        record_boundary(period, app, phase, when="end", meta={"idle_ok": idle, "dispatch": resp})
        try:
            core.reset_farm_to_desktop(s, core.CFG)
        except Exception:
            pass
        ok_dispatch = dispatch_accepted(resp) and idle
        return core.emit(
            {
                "tool": "pro_session",
                "period": period,
                "app": app,
                "idle_ok": idle,
                "dispatch_ok": ok_dispatch,
                "dispatch": resp,
            },
            core.OK if ok_dispatch else core.GENERIC,
            core.RUN_LOG,
        )
    finally:
        lease.__exit__(None, None, None)


if __name__ == "__main__":
    raise SystemExit(main())