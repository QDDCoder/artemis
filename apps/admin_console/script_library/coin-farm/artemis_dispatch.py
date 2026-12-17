#!/usr/bin/env python3
"""向本地 Artemis UI 下发 flash/pro goal 并等待设备释放。"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

import core


def _api_base(cfg=None):
    cfg = cfg or core.CFG
    return (cfg.get("artemis", {}).get("api") or "http://127.0.0.1:8000/api/devices").replace(
        "/api/devices", ""
    )


def dispatch_goal(goal: str, *, profile: str = "flash", serial: str | None = None) -> dict:
    cfg = core.CFG
    serial = serial or core.serial(cfg)
    url = f"{_api_base(cfg)}/api/run"
    body = json.dumps({
        "goal": goal,
        "profile": profile,
        "device_serial": serial,
        "ingress": "coin_farm",
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"status": "error", "http": e.code, "detail": e.read().decode()[:500]}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def dispatch_accepted(resp: dict) -> bool:
    if not resp or resp.get("status") in ("error", "rejected"):
        return False
    if resp.get("enqueued_count", 0) > 0:
        return True
    tasks = resp.get("tasks") or []
    return bool(tasks) and resp.get("status") not in ("rejected",)


def wait_device_idle(timeout_seconds: float = 900, poll: float = 5.0) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        busy, _ = core.artemis_busy()
        holder = core.lease_holder()
        if busy is not True and not holder:
            return True
        time.sleep(poll)
    return False