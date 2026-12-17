#!/usr/bin/env python3
"""单段纯推荐流刷视频（单发）：brush_one.py <app> <minutes>

硬边界：只做与任务中心/签到/广告/金币档位完全无关的机械上滑。
禁止进入金币中心/任务页，禁止点「去看视频」赚钱入口，禁止领档位/宝箱/广告。
高价值（含抖音看视频档位领取）一律交给 Artemis goal。
"""
import os
import random
import sys
import time

import core

NOTE_CODE = {"no_device": core.NO_DEVICE, "locked": core.LOCKED}

# 误入赚钱页时的信号——发现则再截图问 vLLM
EARN_PAGE_HINTS = (
    "金币中心", "金币收益", "现金收益", "任务中心", "去看视频", "看广告得",
    "逛街赚钱", "开宝箱", "签到领", "赚金币", "待赚",
)
def dismiss_blocking_popup(s, cfg):
    """只清挡住刷流的遮罩；不主动领任务奖励。"""
    xml = core.ui_dump(s)
    # 避开领取类，免得脚本顺手做高价值
    blockish = ["我知道了", "关闭", "以后再说", "取消", "跳过"]
    hit = core.find_node(xml, blockish) if xml else None
    if hit:
        core.tap(s, hit[0], hit[1])
        return True
    return False


def swipe_up(s):
    core.adb(s, "shell", "input", "swipe", str(random.randint(480, 600)), "1900",
             str(random.randint(460, 620)), "650", str(random.randint(220, 420)))


def watch_gap(cfg):
    lo, hi = cfg["brush"].get("gap_seconds", [13, 32])
    return random.uniform(float(lo), float(hi))


def go_home_feed(s, app, cfg):
    """回到 App 内推荐首页（底栏「首页」Tab 的推荐流），不是手机的系统桌面。"""
    a = cfg["apps"][app]
    # 底部「首页」大致位置（三 App 极速版常见）
    home_taps = {
        "douyin": (140, 2300),
        "baidu": (130, 2300),
        "toutiao": (140, 2300),
    }
    for _ in range(3):
        core.adb(s, "shell", "input", "keyevent", "KEYCODE_BACK")
        time.sleep(0.6)
    if core.focus_pkg(s) != a["pkg"]:
        core.recover_app(s, a["pkg"], cfg)
    xy = home_taps.get(app) or (140, 2300)
    core.tap(s, xy[0], xy[1], wait=2.5)
    dismiss_blocking_popup(s, cfg)
    return core.focus_pkg(s) == a["pkg"]


def on_earn_page(xml):
    if not xml:
        return False
    return any(k in xml for k in EARN_PAGE_HINTS)


def emit_supervisor_handoff(s, app, n, t0, sup=None, *, note: str):
    core.screenshot(s, f"{app}_supervisor_handoff")
    payload = {
        "tool": "brush_one", "app": app, "result": "supervisor_escalate",
        "videos": n, "seconds": int(time.time() - t0), "mode": "pure_feed",
        "handoff": "keep_foreground",
        "note": note,
    }
    if sup:
        payload["supervisor"] = sup
    return core.emit(payload, core.SUPERVISOR_ESCALATE, core.RUN_LOG)


def run(app, minutes=10.0, *, warm_start: bool = False):
    cfg = core.CFG
    if app not in cfg["apps"]:
        return core.emit({"tool": "brush_one", "app": app, "result": "unknown_app"}, core.GENERIC, core.RUN_LOG)
    a = cfg["apps"][app]
    s = core.serial(cfg)
    try:
        lease = core.DeviceLease(f"brush_one:{app}")
        lease.__enter__()
    except core.LeaseBusy as e:
        return core.emit({"tool": "brush_one", "app": app, "result": "busy", "note": str(e)}, core.BUSY)
    try:
        ok, note, _ = core.ensure_ready(s, cfg)
        if not ok:
            return core.emit({"tool": "brush_one", "app": app, "result": note},
                             NOTE_CODE.get(note, core.GENERIC), core.RUN_LOG)
        if warm_start:
            if core.focus_pkg(s) != a["pkg"]:
                if not (core.recover_app(s, a["pkg"], cfg) and core.focus_pkg(s) == a["pkg"]):
                    core.screenshot(s, app + "_warmfail")
                    return core.emit({"tool": "brush_one", "app": app, "result": "not_foreground",
                                      "focus": core.focus_pkg(s)}, core.NOT_FOREGROUND, core.RUN_LOG)
            core.nudge_awake(s)
        else:
            if not core.launch(s, a["pkg"]):
                if not (core.recover_app(s, a["pkg"], cfg) and core.focus_pkg(s) == a["pkg"]):
                    core.screenshot(s, app + "_launchfail")
                    return core.emit({"tool": "brush_one", "app": app, "result": "not_foreground",
                                      "focus": core.focus_pkg(s)}, core.NOT_FOREGROUND, core.RUN_LOG)
            if not go_home_feed(s, app, cfg):
                core.screenshot(s, app + "_nohome")
                return core.emit({"tool": "brush_one", "app": app, "result": "not_foreground",
                                  "focus": core.focus_pkg(s)}, core.NOT_FOREGROUND, core.RUN_LOG)

        dt_cfg = cfg.get("daytime") or {}
        supervisor_on = bool(dt_cfg.get("supervisor_enabled", True))
        patrol_every = int(dt_cfg.get("patrol_every_videos", 12))
        hy_strikes = 0
        stuck_strikes = 0

        orig_brightness = core.brightness(s, 8)  # 亮屏最低亮度；息屏不计观看时长
        target = float(minutes) * 60
        t0 = time.time()
        n = stray = 0

        def emit_stuck_abort(sup):
            core.screenshot(s, f"{app}_stuck_abort")
            core.shell(s, "am force-stop " + a["pkg"])
            return core.emit({
                "tool": "brush_one", "app": app, "result": "stuck_feed",
                "videos": n, "seconds": int(time.time() - t0), "mode": "pure_feed",
                "supervisor": sup,
            }, core.STUCK, core.RUN_LOG)

        def run_patrol(tag: str, *, one_shot: bool = False) -> int | None:
            nonlocal hy_strikes, stuck_strikes
            if not supervisor_on:
                return None
            note = "earn_page_vllm" if one_shot else "patrol_escalate"
            try:
                from screen_supervisor import (
                    inspect,
                    should_abort_stuck,
                    should_escalate,
                    vllm_answered,
                )
                shot = core.screenshot(s, f"{tag}_{app}_{int(time.time())}", subdir="supervisor")
                sup = inspect(s, app, shot)
                if not vllm_answered(sup):
                    if not one_shot:
                        hy_strikes = 0
                        stuck_strikes = 0
                    return None
                if one_shot:
                    if should_escalate(sup, strikes=1, required_strikes=1):
                        core.nudge_awake(s)
                        return emit_supervisor_handoff(s, app, n, t0, sup, note=note)
                    if should_abort_stuck(sup, strikes=1, required_strikes=1):
                        return emit_stuck_abort(sup)
                    return None
                action = sup.get("action")
                if action == "need_high_yield":
                    hy_strikes += 1
                    stuck_strikes = 0
                    if should_escalate(sup, strikes=hy_strikes):
                        core.nudge_awake(s)
                        return emit_supervisor_handoff(s, app, n, t0, sup, note=note)
                elif action == "stuck_feed":
                    stuck_strikes += 1
                    hy_strikes = 0
                    if should_abort_stuck(sup, strikes=stuck_strikes):
                        return emit_stuck_abort(sup)
                else:
                    hy_strikes = 0
                    stuck_strikes = 0
            except Exception as e:
                core.append_jsonl(
                    core.RUN_LOG,
                    {"tool": "brush_one", "app": app, "supervisor_error": str(e)[:200]},
                )
            return None

        if patrol_every > 0:
            rc = run_patrol("patrol_boot")
            if rc is not None:
                return rc

        while time.time() - t0 < target:
            gap = watch_gap(cfg)
            if target - (time.time() - t0) < gap:
                break
            time.sleep(gap)
            swipe_up(s)
            n += 1
            if patrol_every > 0 and n % patrol_every == 0:
                rc = run_patrol("patrol")
                if rc is not None:
                    return rc
            if n % 5 == 0:
                core.nudge_awake(s)
            if n % int(cfg["brush"].get("verify_every", 3)) == 0:
                if core.focus_pkg(s) != a["pkg"]:
                    stray += 1
                    if stray > int(cfg["brush"].get("recover_attempts", 2)):
                        return core.emit({"tool": "brush_one", "app": app, "result": "stray",
                                          "videos": n}, core.STUCK, core.RUN_LOG)
                    core.recover_app(s, a["pkg"], cfg)
                    go_home_feed(s, app, cfg)
                    continue
                xml = core.ui_dump(s) or ""
                if on_earn_page(xml):
                    # 粗筛离开推荐流后交给 vLLM 判断是否交棒，不用关键词决定开宝箱
                    rc = run_patrol("earn_probe", one_shot=True)
                    if rc is not None:
                        return rc
                    core.screenshot(s, f"{app}_earn_trap")
                    go_home_feed(s, app, cfg)
        core.screenshot(s, app + "_end")
        core.shell(s, "am force-stop " + a["pkg"])
        st = core.load_state()
        st["last_app"] = app
        st["last_result"] = "ok"
        core.save_state(st)
        return core.emit({
            "tool": "brush_one", "app": app, "result": "ok", "videos": n,
            "seconds": int(time.time() - t0), "mode": "pure_feed",
            "warm_start": warm_start,
        }, core.OK, core.RUN_LOG)
    finally:
        if "orig_brightness" in locals() and orig_brightness:
            core.brightness(s, orig_brightness)
        lease.__exit__()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: brush_one.py <app> <minutes>")
        sys.exit(2)
    warm = os.environ.get("COIN_FARM_BRUSH_WARM") == "1"
    sys.exit(run(sys.argv[1], float(sys.argv[2]), warm_start=warm))
