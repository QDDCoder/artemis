#!/usr/bin/env python3
"""从 automations_seed.json 恢复 CF 自动化，并套用最新吃满 goal 约束。"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

# Artemis admin_console on path
_ADMIN = Path(__file__).resolve().parents[2]
if str(_ADMIN) not in sys.path:
    sys.path.insert(0, str(_ADMIN))

from services.automation_scheduler import compute_next_run  # noqa: E402
from services.automation_store import automation_store  # noqa: E402

from eat_full_goals import (  # noqa: E402
    EVENING_EAT_FULL_BY_AUTOMATION_ID,
    MORNING_SIGN_BY_AUTOMATION_ID,
    SCREEN_RULES,
    SEGMENT_PURE_FEED_FALLBACK,
)

DINGTALK_ON_GOAL = (
    "打开钉钉（com.alibaba.android.rimet）。先点底部「打卡」进打卡页。"
    "本任务仅上班打卡：仅当主按钮文案为「上班打卡」时点击一次；"
    "若打开即已显示上班已打卡、或出现自动打卡成功提示、或只有「下班打卡」按钮，"
    "禁止点击任何打卡按钮，不要重复打卡；记录页面状态后回桌面。"
)
DINGTALK_OFF_GOAL = (
    "打开钉钉（com.alibaba.android.rimet）。先点底部「打卡」进打卡页。"
    "本任务仅下班打卡：仅当主按钮文案为「下班打卡」时点击一次；"
    "若打开即已显示下班已打卡、或出现自动打卡成功提示、或只有「上班打卡」按钮，"
    "禁止点击任何打卡按钮，不要重复打卡；记录页面状态后回桌面。"
)

USB = "to7xmvinsouomva6"
SEED_PATH = Path(__file__).with_name("automations_seed.json")

PRO_SESSION_BY_AID = {
    "auto_c4morn_b030134a": ("morning", "douyin"),
    "auto_c4morn_6b670b95": ("morning", "baidu"),
    "auto_c4morn_17d4aac8": ("morning", "toutiao"),
    "auto_b030134a4b3c": ("evening", "douyin"),
    "auto_6b670b95032e": ("evening", "baidu"),
    "auto_17d4aac81f86": ("evening", "toutiao"),
}

SCRIPT_ACTION = {
    "requires_device": True,
    "fallback_goal": "",
    "fallback_on_exit_codes": [4, 5, 7],
    "fallback_cooldown_seconds": 1800,
}

STRIP_KEYS = {
    "last_run_at",
    "last_run_session_id",
    "last_status",
    "last_error",
    "next_run_at",
    "created_at",
    "updated_at",
}


def patch_record(rec: dict) -> dict:
    out = {k: v for k, v in rec.items() if k not in STRIP_KEYS}
    out["device_serial"] = USB
    aid = out.get("automation_id")
    if aid in PRO_SESSION_BY_AID:
        period, app_key = PRO_SESSION_BY_AID[aid]
        out["action_type"] = "script"
        out["profile"] = "flash"
        out["goal"] = ""
        out["action_config"] = {
            **SCRIPT_ACTION,
            "script_id": "coin-farm/pro-session",
            "args": [period, app_key],
            "timeout_seconds": 3900,
        }
    elif aid in MORNING_SIGN_BY_AUTOMATION_ID:
        out["profile"] = "pro"
        out["goal"] = MORNING_SIGN_BY_AUTOMATION_ID[aid]
    elif aid in EVENING_EAT_FULL_BY_AUTOMATION_ID:
        out["profile"] = "pro"
        out["goal"] = EVENING_EAT_FULL_BY_AUTOMATION_ID[aid]
    if aid == "auto_134c71b33df7":
        out["goal"] = DINGTALK_ON_GOAL
    if aid == "auto_f87fab75ad25":
        out["goal"] = DINGTALK_OFF_GOAL
    if aid == "auto_7966933b1cd3":
        cfg = dict(out.get("action_config") or {})
        cfg["fallback_goal"] = SEGMENT_PURE_FEED_FALLBACK
        cfg["timeout_seconds"] = 40000
        out["action_config"] = cfg
        tc = dict(out.get("trigger_config") or {})
        tc["minutes"] = 1
        out["trigger_config"] = tc
    if out.get("name", "").startswith("钉钉") and out.get("goal"):
        g = out["goal"].rstrip()
        if "息屏" not in g:
            out["goal"] = f"{g}{SCREEN_RULES}"
    return out


def upsert(payload: dict) -> str:
    aid = payload["automation_id"]
    payload["next_run_at"] = compute_next_run(
        payload["trigger_type"], payload.get("trigger_config") or {}, datetime.now()
    )
    if automation_store.get(aid):
        automation_store.update(aid, payload)
        return "updated"
    automation_store.create(payload)
    return "created"


def clear_orphans(keep_ids: set[str]) -> int:
    removed = 0
    for row in automation_store.list():
        aid = row["automation_id"]
        if aid not in keep_ids:
            automation_store.delete(aid)
            removed += 1
    return removed


def main() -> int:
    if not SEED_PATH.is_file():
        print(f"missing seed: {SEED_PATH}", file=sys.stderr)
        return 1
    records = json.loads(SEED_PATH.read_text(encoding="utf-8"))["automations"]
    keep_ids = {r["automation_id"] for r in records}
    removed = clear_orphans(keep_ids)
    counts = {"created": 0, "updated": 0}
    for rec in records:
        payload = patch_record(rec)
        action = upsert(payload)
        counts[action] += 1
        print(payload["automation_id"], action, payload["name"], "enabled=", payload.get("enabled"))
    total = len(automation_store.list())
    print(f"done: {counts}, removed_orphans={removed}, total_in_db={total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())