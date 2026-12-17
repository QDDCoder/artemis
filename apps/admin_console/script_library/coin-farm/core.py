#!/usr/bin/env python3
"""coin-farm 业务适配层：只剩金币业务，其余全部委托原子层 android-core。

分层约定（不要再往本文件加通用实现）：
- 通用能力（adb/自愈/解锁/UI 解析/截图/JSON 状态/JSONL/文件租约）在
  `../android-core/android_core.py`，本模块只做签名适配与业务配置；
- 本模块独有：config.json 业务表、DATA_DIR 下的 state/run 语义、
  Artemis busy 探针、按业务配置选设备与解锁、跑偏恢复、截图留存清理。
- 出口码分级：0 ok / 1 generic / 2 no_device / 3 locked / 4 not_foreground /
  5 entry_not_found / 6 busy_or_leased / 7 stuck_or_trap。
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "android-core"))
import android_core as ac  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("COIN_FARM_DATA", "/home/ubuntu/data/coin-farm")
STATE_FILE = os.path.join(DATA_DIR, "logs", "state.json")
RUN_LOG = os.path.join(DATA_DIR, "logs", "run.jsonl")
LEASE_PATH = os.path.join(DATA_DIR, "logs", "device.lease")

OK, GENERIC, NO_DEVICE, LOCKED, NOT_FOREGROUND, ENTRY_NOT_FOUND, BUSY, STUCK, SUPERVISOR_ESCALATE = (
    0, 1, 2, 3, 4, 5, 6, 7, 8,
)

LeaseBusy = ac.LeaseBusy


def load_config():
    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        return json.load(f)


CFG = load_config()


def pin(cfg=None):
    cfg = cfg or CFG
    for env_name in (cfg["unlock"].get("pin_env", ""), "ARTEMIS_UNLOCK_PIN"):
        env = os.environ.get(env_name, "").strip()
        if env:
            return env
    return str(cfg["unlock"].get("pin", ""))


def _adb_devices():
    """adb devices 原始文本（status.py 的在线判定按文本匹配，保留此形态）。"""
    try:
        import subprocess
        return subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return ""


def serial(cfg=None):
    cfg = cfg or CFG
    env = os.environ.get(cfg["device"].get("env_serial", ""), "").strip()
    if env:
        return env
    listed = _adb_devices()
    for s in cfg["device"].get("candidates", []):
        if s + "\tdevice" in listed:
            return s
    return (cfg["device"].get("candidates") or [""])[0]


def adb(serial_, *args, timeout=25):
    try:
        return ac.adb(serial_, *args, timeout=timeout)
    except Exception:
        return None


def shell(serial_, cmd, timeout=25):
    return ac.shell(serial_, cmd, timeout=timeout).strip()


def focus_pkg(serial_):
    return ac.focus_pkg(serial_) or ""


def focus_raw(serial_):
    return shell(serial_, "dumpsys window | grep mCurrentFocus")


def locked(serial_):
    return ac.locked(serial_)


def online(serial_, heal=True):
    """返回 (ok, healed_by)。阶梯：reconnect -> 重启 adb server -> 复检。"""
    if serial_ + "\tdevice" in _adb_devices():
        return True, ""
    if not heal:
        return False, ""
    import subprocess
    if ":" in str(serial_):
        subprocess.run(["adb", "connect", str(serial_)], capture_output=True, text=True, timeout=15)
        time.sleep(2)
        if serial_ + "\tdevice" in _adb_devices():
            return True, "adb_connect"
    subprocess.run(["adb", "reconnect", "offline"], capture_output=True, timeout=20)
    subprocess.run(["adb", "-s", serial_, "reconnect"], capture_output=True, timeout=20)
    time.sleep(3)
    if serial_ + "\tdevice" in _adb_devices():
        return True, "reconnect"
    if CFG["device"].get("adb_restart_heal", True):
        subprocess.run(["adb", "kill-server"], capture_output=True, timeout=20)
        time.sleep(1)
        subprocess.run(["adb", "start-server"], capture_output=True, timeout=30)
        time.sleep(3)
        if serial_ + "\tdevice" in _adb_devices():
            return True, "adb_server_restart"
    return False, ""


def unlock(s, cfg=None):
    cfg = cfg or CFG
    u = cfg["unlock"]
    return ac.unlock_with(s, pin=pin(cfg), strategies=u.get("strategies"),
                          swipe=u.get("swipe"), attempts=int(u.get("attempts", 3)))


def battery_status(s):
    """返回 (level 0-100 or None, plugged bool)。"""
    raw = shell(s, "dumpsys battery", timeout=15) or ""
    level, plugged = None, False
    for line in raw.splitlines():
        t = line.strip()
        if t.startswith("level:"):
            try:
                level = int(t.split(":", 1)[1].strip())
            except ValueError:
                pass
        if any(x in t for x in ("AC powered: true", "USB powered: true", "Wireless powered: true")):
            plugged = True
    return level, plugged


def battery_gate(s, cfg=None):
    """电量低于 stop_below 时阻塞等待至 resume_at（需插电充电）。返回 (ok, detail)。"""
    cfg = cfg or CFG
    b = cfg.get("battery") or {}
    if not b.get("enabled", True):
        return True, {}
    try:
        low = int(b.get("stop_below", 20))
        hi = int(b.get("resume_at", 80))
        poll = max(15, int(b.get("poll_seconds", 45)))
    except (TypeError, ValueError):
        return True, {}
    level, plugged = battery_status(s)
    if level is None or level >= low:
        return True, {"level": level, "plugged": plugged}
    t0 = time.time()
    append_jsonl(RUN_LOG, {
        "tool": "battery_gate", "result": "charging_wait", "level": level,
        "plugged": plugged, "target": hi,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    while level is not None and level < hi:
        time.sleep(poll)
        if s + "\tdevice" not in _adb_devices():
            return False, {"reason": "no_device_during_charge"}
        level, plugged = battery_status(s)
    append_jsonl(RUN_LOG, {
        "tool": "battery_gate", "result": "charging_done",
        "level": level, "seconds": int(time.time() - t0),
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    return True, {"level": level, "plugged": plugged, "wait_seconds": int(time.time() - t0)}


def keep_awake(s):
    """插电常亮（USB stayon）+ 唤醒 + 清靠近感应罩层。"""
    return ac.keep_awake(s)


def nudge_awake(s):
    """长任务循环里轻量续命：刷新 USB stay-on 与显示超时，避免中途息屏。"""
    keep_awake(s)
    adb(s, "shell", "input", "keyevent", "KEYCODE_UNKNOWN")
    raw = focus_raw(s)
    if "ScreenOnProximitySensorGuide" in (raw or ""):
        for _ in range(3):
            adb(s, "shell", "input", "keyevent", "KEYCODE_BACK")
            time.sleep(0.5)


def ensure_ready(s=None, cfg=None):
    """返回 (ok, note, detail)。note 即失败码语义：no_device / locked / ok。"""
    cfg = cfg or CFG
    s = s or serial(cfg)
    ok, healed = online(s)
    if not ok:
        return False, "no_device", {"serial": s, "healed_by": healed}
    bat_ok, bat = battery_gate(s, cfg)
    if not bat_ok:
        return False, "no_device", {"serial": s, "battery": bat}
    stay_ok = keep_awake(s)
    time.sleep(1.0)
    raw = focus_raw(s)
    if "ScreenOnProximitySensorGuide" in (raw or ""):
        for _ in range(4):
            adb(s, "shell", "input", "keyevent", "KEYCODE_BACK"); time.sleep(0.8)
    if locked(s) and not unlock(s, cfg):
        return False, "locked", {"serial": s, "healed_by": healed, "stay_on": stay_ok}
    adb(s, "shell", "wm", "dismiss-keyguard"); time.sleep(1.5)
    # Re-assert after unlock — some MIUI builds drop stayon across keyguard.
    keep_awake(s)
    detail = {"serial": s, "healed_by": healed, "focus": focus_pkg(s), "stay_on": stay_ok}
    if bat.get("wait_seconds"):
        detail["battery_wait_seconds"] = bat["wait_seconds"]
    if bat.get("level") is not None:
        detail["battery_level"] = bat["level"]
    return True, "ok", detail


def ui_dump(s):
    return ac.ui_dump(s)


def find_node(xml, texts):
    """按 node text 找中心点（业务关键词历来只认 text，不认 desc）。"""
    if not xml:
        return None
    for n in ac.parse_nodes(xml):
        t = n["text"]
        if t and any(t == k or (len(k) >= 2 and k in t) for k in texts):
            return (n["cx"], n["cy"])
    return None


def tap(s, x, y, wait=1.5):
    ac.tap(s, x, y, wait=wait)


def launch(s, pkg, wait=(6.0, 10.0)):
    return ac.launch(s, pkg, wait=wait)


def recover_app(s, pkg, cfg=None):
    cfg = cfg or CFG
    if focus_pkg(s) == pkg:
        return True
    for _ in range(int(cfg["stray"].get("relaunch_retries", 2))):
        ac.force_stop(s, pkg)
        time.sleep(1)
        adb(s, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
        time.sleep(6)
        if focus_pkg(s) == pkg:
            return True
        if locked(s):
            unlock(s, cfg)
    return focus_pkg(s) == pkg


def screenshot(s, tag, subdir="shots"):
    d = os.path.join(DATA_DIR, "logs", subdir)
    os.makedirs(d, exist_ok=True)
    from datetime import datetime
    p = os.path.join(d, f"{datetime.now().date().isoformat()}_{tag}.png")
    try:
        ac.screenshot(s, p)
    except Exception:
        pass
    return p


def brightness(s, value=None):
    return ac.brightness(s, value)


def artemis_busy(cfg=None):
    cfg = cfg or CFG
    try:
        with urllib.request.urlopen(cfg["artemis"]["api"], timeout=4) as r:
            devs = json.loads(r.read().decode()).get("devices", [])
        return any(d.get("is_busy") for d in devs), devs
    except Exception:
        return None, []


class DeviceLease(ac.FileLease):
    """脚本侧独占租约：flock + Artemis busy 探针，机制在原子层 FileLease。

    调度器（Artemis automation）下发时已代持设备锁并注入
    ARTEMIS_DEVICE_LOCK_HELD=1，此时 is_busy 看到的是自己的锁，不应自锁。
    """

    def __init__(self, holder):
        super().__init__(
            LEASE_PATH, holder,
            busy_check=lambda: bool(artemis_busy()[0]),
            skip_busy_check=os.environ.get("ARTEMIS_DEVICE_LOCK_HELD") == "1",
        )


def lease_holder():
    return ac.lease_holder(LEASE_PATH)


def load_state():
    return ac.load_json_file(STATE_FILE)


def save_state(st):
    ac.atomic_write_json(STATE_FILE, st)


def append_jsonl(path, rec):
    return ac.append_jsonl(path, rec)


def emit(rec, code=OK, log_path=None):
    return ac.emit_logged(rec, code, log_path)


def farm_packages(cfg=None):
    cfg = cfg or CFG
    return [info["pkg"] for info in cfg.get("apps", {}).values()]


def reset_farm_to_desktop(serial_, cfg=None):
    """段末/切换前：强杀主农场 App + 钉钉，回到桌面。"""
    cfg = cfg or CFG
    pkgs = set(farm_packages(cfg))
    pkgs.add("com.alibaba.android.rimet")
    for pkg in pkgs:
        shell(serial_, f"am force-stop {pkg}")
    shell(serial_, "input keyevent 3")


def prune_screenshots(retention_days=None):
    """截图留存清理：删 DATA_DIR/logs 下超过留存期的 PNG，返回删除数。

    历史教训：ads/shots 截图曾无界增长到 300M+。留存期走
    config.data.screenshot_retention_days，默认 7 天；每天最多跑一次
    （daytime_tick 按 state.prune_date 节流，手动调用不受限）。
    """
    if retention_days is None:
        retention_days = int(CFG.get("data", {}).get("screenshot_retention_days", 7))
    cutoff = time.time() - retention_days * 86400
    removed = 0
    base = os.path.join(DATA_DIR, "logs")
    for root, _dirs, files in os.walk(base):
        for name in files:
            if not name.endswith(".png"):
                continue
            p = os.path.join(root, name)
            try:
                if os.path.getmtime(p) < cutoff:
                    os.remove(p); removed += 1
            except OSError:
                pass
    return removed
