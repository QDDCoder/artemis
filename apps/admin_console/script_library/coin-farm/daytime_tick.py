#!/usr/bin/env python3
"""白天农场：按 3:2:1 连续执行刷流单位，上一单元结束立刻下一单元，直到静默/休息窗。

打卡、晨间、晚间由调度更高优先级抢占。自动化 interval 仅作意外退出后的唤醒（1 分钟）。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime

import brush_one
import core
from artemis_dispatch import dispatch_accepted, dispatch_goal
from eat_full_goals import DAYTIME_PULSE_BY_APP, daytime_pulse_goal_for_app
from schedule_windows import in_quiet_for_segment, rest_block
from session_revenue import log_event, record_boundary

PAGE_FAIL_CODES = {core.NOT_FOREGROUND, core.ENTRY_NOT_FOUND, core.STUCK}
SKIP_AFTER_FAILS = 3


def unit_queue(cfg):
    dt = cfg.get("daytime") or {}
    q = dt.get("unit_weights") or ["douyin", "douyin", "douyin", "baidu", "baidu", "toutiao"]
    return [a for a in q if a in cfg.get("apps", {})]


def _parse_last_json(stdout: str | None) -> dict:
    for line in reversed((stdout or "").splitlines()):
        if line.strip().startswith("{"):
            try:
                import json
                return json.loads(line)
            except Exception:
                pass
    return {}


def run_brush(app, minutes, *, warm: bool = False):
    minutes = max(0.5, float(minutes))
    env = {**os.environ, "COIN_FARM_BRUSH_WARM": "1" if warm else "0"}
    p = subprocess.run(
        [sys.executable, "brush_one.py", app, str(minutes)],
        capture_output=True,
        text=True,
        timeout=int(minutes * 60 + 300),
        env=env,
    )
    return p.returncode, _parse_last_json(p.stdout)


def feed_ready_after_pulse(s, app, cfg) -> bool:
    try:
        from screen_supervisor import inspect, vllm_answered
        shot = core.screenshot(s, f"after_pulse_{app}_{int(time.time())}", subdir="supervisor")
        sup = inspect(s, app, shot)
    except Exception:
        return False
    if not vllm_answered(sup):
        return False
    return sup.get("scene") == "pure_feed" and sup.get("action") == "continue_feed"


def _pulse_goal(app: str, reason: str, supervisor: dict | None) -> str:
    patrol_handoff = reason in (
        "patrol", "patrol_escalate", "earn_page_vllm", "earn_page_handoff",
    ) or bool(supervisor)
    goal = daytime_pulse_goal_for_app(app, from_patrol=patrol_handoff) if patrol_handoff else DAYTIME_PULSE_BY_APP[app]
    if supervisor:
        extra = (
            f" 巡检参考：scene={supervisor.get('scene')} "
            f"confidence={supervisor.get('confidence')} {supervisor.get('reason', '')}"
        )
        goal = goal + extra[:300]
    return goal


def wait_pulse_end(s, app, cfg, timeout_seconds: float) -> tuple[bool, str]:
    """等设备释放；若 Artemis 长时间停在系统桌面（启动器）则放弃等待，交还刷流。"""
    pkg = cfg["apps"][app]["pkg"]
    deadline = time.time() + timeout_seconds
    t0 = time.time()
    launcher_streak = 0
    abort_polls = int((cfg.get("daytime") or {}).get("pulse_abort_home_polls", 4))
    abort_after = float((cfg.get("daytime") or {}).get("pulse_abort_home_seconds", 90))
    while time.time() < deadline:
        busy, _ = core.artemis_busy()
        holder = core.lease_holder()
        if busy is not True and not holder:
            return True, "idle"
        foc = core.focus_pkg(s) or ""
        on_launcher = "miui.home" in foc or foc in ("", "com.android.launcher")
        if on_launcher:
            launcher_streak += 1
        else:
            launcher_streak = 0
        if launcher_streak >= abort_polls and (time.time() - t0) >= abort_after:
            return False, "abort_launcher"
        time.sleep(5.0)
    return False, "timeout"


def run_high_yield_pulse(
    app: str,
    reason: str,
    s,
    cfg,
    pulse_wait: float,
    supervisor: dict | None = None,
) -> tuple[bool, dict]:
    dt = cfg.get("daytime") or {}
    profile = str(dt.get("pulse_profile") or "pro")
    log_event("daytime", app, "high_yield_pulse", "dispatch_start", reason=reason, profile=profile)
    record_boundary("daytime", app, "high_yield_pulse", when="start", meta={"reason": reason})
    goal = _pulse_goal(app, reason, supervisor)
    resp = dispatch_goal(goal, profile=profile, serial=s)
    log_event("daytime", app, "high_yield_pulse", "dispatch_enqueued", response=resp)
    idle, why = wait_pulse_end(s, app, cfg, pulse_wait)
    if why == "abort_launcher":
        log_event(
            "daytime",
            app,
            "high_yield_pulse",
            "pulse_abort_launcher",
            app=app,
            note="stuck_on_system_desktop",
        )
    record_boundary("daytime", app, "high_yield_pulse", when="end",
                    meta={"idle_ok": idle, "dispatch": resp, "profile": profile, "wait": why})
    return dispatch_accepted(resp) and idle, resp


def main():
    cfg = core.CFG
    dt = cfg.get("daytime") or {}
    unit_min = float(dt.get("unit_minutes", 10))
    pulse_wait = float(dt.get("pulse_wait_seconds", 780))
    max_pulses = int(dt.get("max_pulses_per_unit", 2))

    s = core.serial(cfg)
    online_ok, _ = core.online(s, heal=True)
    if online_ok:
        core.keep_awake(s)

    ok, note, _ = core.ensure_ready(s, cfg)
    if not ok:
        return core.emit({"tool": "daytime_tick", "result": note},
                         core.NO_DEVICE if note == "no_device" else core.LOCKED,
                         core.RUN_LOG)

    st = core.load_state()
    today = datetime.now().date().isoformat()
    if st.get("prune_date") != today:
        removed = core.prune_screenshots()
        st = core.load_state()
        st["prune_date"] = today
        st["pruned_count"] = removed
        core.save_state(st)

    st = core.load_state()
    if st.pop("pending_pulse", None) is not None:
        core.save_state(st)

    queue = unit_queue(cfg)
    if not queue:
        queue = list(cfg["apps"].keys())

    try:
        lease = core.DeviceLease("daytime_tick")
        lease.__enter__()
    except core.LeaseBusy as e:
        return core.emit({"tool": "daytime_tick", "result": "busy", "note": str(e)}, core.BUSY)

    units_done = 0
    last_payload: dict = {}

    try:
        while True:
            block = rest_block(cfg, unit_min + 2)
            if block is not None:
                return core.emit({
                    "tool": "daytime_tick", "result": "rest_window",
                    "until": block.strftime("%H:%M"), "serial": s, "units_done": units_done,
                }, core.OK, core.RUN_LOG)

            quiet, why = in_quiet_for_segment()
            if quiet:
                return core.emit({
                    "tool": "daytime_tick", "result": "quiet_window",
                    "reason": why, "units_done": units_done, "last": last_payload,
                }, core.OK, core.RUN_LOG)

            st = core.load_state()
            idx = int(st.get("day_unit_idx", 0))
            app = queue[idx % len(queue)]
            remaining_min = unit_min
            record_boundary("daytime", app, "pure_feed", when="start", meta={"unit_idx": idx})
            unit_advances = False
            pulses_in_unit = 0
            last_seg: dict = {}
            brush_warm = False

            while remaining_min >= 0.5:
                quiet_inner, why_inner = in_quiet_for_segment()
                if quiet_inner:
                    log_event("daytime", app, "pure_feed", "unit_abort_quiet", reason=why_inner)
                    unit_advances = True
                    break

                if lease is not None:
                    lease.__exit__(None, None, None)
                    lease = None
                rc, out = run_brush(app, remaining_min, warm=brush_warm)
                brush_warm = False
                try:
                    lease = core.DeviceLease("daytime_tick")
                    lease.__enter__()
                except core.LeaseBusy as e:
                    return core.emit({"tool": "daytime_tick", "result": "busy_after_brush",
                                      "note": str(e)}, core.BUSY)
                spent = float(out.get("seconds") or 0) / 60.0
                if spent > 0:
                    remaining_min = max(0.0, remaining_min - spent)
                last_seg = {
                    "kind": "brush", "app": app, "rc": rc, "result": out.get("result"),
                    "videos": out.get("videos"), "mode": out.get("mode"),
                    "remaining_min": round(remaining_min, 2),
                }
                if rc == core.BUSY:
                    return core.emit({"tool": "daytime_tick", **last_seg, "unit_idx": idx},
                                     core.BUSY, core.RUN_LOG)

                if rc == core.SUPERVISOR_ESCALATE:
                    if pulses_in_unit >= max_pulses:
                        log_event("daytime", app, "high_yield_pulse", "pulse_cap_skip",
                                  pulses_in_unit=max_pulses, remaining_min=remaining_min)
                        unit_advances = True
                        last_seg["pulse_capped"] = True
                        break
                    reason = out.get("note") or (out.get("supervisor") or {}).get("reason", "patrol_escalate")
                    log_event("daytime", app, "pure_feed", "supervisor_escalate",
                              supervisor=out.get("supervisor"), handoff_note=out.get("note"))
                    lease.__exit__(None, None, None)
                    lease = None
                    sup = out.get("supervisor")
                    if reason == "patrol":
                        reason = "patrol_escalate"
                    pulse_t0 = time.time()
                    ok_pulse, resp = run_high_yield_pulse(
                        app, reason, s, cfg, pulse_wait, supervisor=sup,
                    )
                    pulse_min = (time.time() - pulse_t0) / 60.0
                    remaining_min = max(0.0, remaining_min - pulse_min)
                    try:
                        lease = core.DeviceLease("daytime_tick:after_pulse")
                        lease.__enter__()
                    except core.LeaseBusy:
                        return core.emit({"tool": "daytime_tick", "result": "busy_after_pulse"},
                                         core.BUSY)
                    pulses_in_unit += 1
                    last_seg["pulse_min"] = round(pulse_min, 2)
                    last_seg["remaining_after_pulse"] = round(remaining_min, 2)
                    if not ok_pulse:
                        log_event("daytime", app, "high_yield_pulse", "pulse_incomplete",
                                  dispatch=resp, remaining_min=remaining_min, pulse_min=pulse_min)
                    if remaining_min >= 0.5:
                        if lease is not None:
                            lease.__exit__(None, None, None)
                            lease = None
                        if not feed_ready_after_pulse(s, app, cfg):
                            brush_one.go_home_feed(s, app, cfg)
                        try:
                            lease = core.DeviceLease("daytime_tick")
                            lease.__enter__()
                        except core.LeaseBusy:
                            return core.emit({"tool": "daytime_tick", "result": "busy_after_pulse_feed"},
                                             core.BUSY)
                        brush_warm = True
                        continue
                    unit_advances = True
                    break

                stuck_early = out.get("result") == "stuck_feed"
                if stuck_early:
                    unit_advances = True
                    last_seg["stuck_early"] = True
                    break

                if rc == 0:
                    unit_advances = True
                    break

                if rc in PAGE_FAIL_CODES:
                    st = core.load_state()
                    key = f"daytime:{app}"
                    if st.get("fail_day") != datetime.now().date().isoformat():
                        st["fail_counts"] = {}
                        st["fail_day"] = datetime.now().date().isoformat()
                    fail_count = int(st.get("fail_counts", {}).get(key, 0)) + 1
                    st.setdefault("fail_counts", {})[key] = fail_count
                    if fail_count >= SKIP_AFTER_FAILS:
                        unit_advances = True
                        st["fail_counts"].pop(key, None)
                    core.save_state(st)
                    break

                return core.emit({
                    "tool": "daytime_tick", **last_seg, "unit_idx": idx,
                }, rc, core.RUN_LOG)

            st = core.load_state()
            record_boundary(
                "daytime", app, "pure_feed", when="end",
                meta={"unit_idx": idx, "pulses": pulses_in_unit, "seg": last_seg},
            )
            if unit_advances:
                st["day_unit_idx"] = idx + 1
            st["last_daytime"] = {
                **last_seg, "unit_idx": idx, "pulses_in_unit": pulses_in_unit,
                "ts": datetime.now().isoformat(timespec="seconds"),
            }
            core.save_state(st)
            try:
                core.reset_farm_to_desktop(s, cfg)
            except Exception:
                pass
            last_payload = {**last_seg, "unit_idx": idx, "pulses_in_unit": pulses_in_unit}
            units_done += 1
            continue
    finally:
        if lease is not None:
            lease.__exit__(None, None, None)


if __name__ == "__main__":
    sys.exit(main())