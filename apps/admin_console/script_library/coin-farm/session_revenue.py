#!/usr/bin/env python3
"""分时段会话收益记账（session_revenue.jsonl），便于复盘晨/晚/白天。"""
from __future__ import annotations

import os
from datetime import datetime

import core
import revenue

SESSION_LOG = os.path.join(core.DATA_DIR, "logs", "session_revenue.jsonl")


def record_boundary(
    period: str,
    app: str,
    phase: str,
    *,
    when: str = "start",
    meta: dict | None = None,
    holder: str = "session_revenue",
) -> dict:
    """period: morning|evening|daytime; phase: pure_feed|high_yield_pulse|evening_block|morning_block"""
    reading = revenue.record_apps([app], holder=holder)[0]
    rec = {
        "tool": "session_revenue",
        "when": when,
        "period": period,
        "phase": phase,
        "app": app,
        "coins": reading.get("coins"),
        "cash_yuan": reading.get("cash_yuan"),
        "value_yuan": revenue.value_yuan(reading),
        "source": reading.get("source"),
        "ts": datetime.now().isoformat(timespec="seconds"),
    }
    if meta:
        rec["meta"] = meta
    core.append_jsonl(SESSION_LOG, rec)
    return rec


def log_event(period: str, app: str, phase: str, event: str, **fields) -> dict:
    rec = {
        "tool": "session_revenue",
        "event": event,
        "period": period,
        "phase": phase,
        "app": app,
        "ts": datetime.now().isoformat(timespec="seconds"),
        **fields,
    }
    core.append_jsonl(SESSION_LOG, rec)
    return rec