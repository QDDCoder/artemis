#!/usr/bin/env python3
"""Generic Android atomic capabilities (business-free).

Every function here is a small, deterministic adb primitive any business
pack can compose: device presence with self-healing, wake/unlock, launch,
UI hierarchy dump + text lookup, tap/swipe, screenshot, home. No app table,
no schedules, no business rules — those live in business packs (coin-farm)
or in Artemis agent goals.

Device serial resolution: --serial arg > $ARTEMIS_DEVICE_SERIAL > the only
online device. Unlock PIN (if needed) comes from $ARTEMIS_UNLOCK_PIN.
All tools print one JSON line and use graded exit codes:
0 ok / 2 no_device / 3 locked / 4 not_foreground / 5 not_found / 6 busy.
"""
from __future__ import annotations

import fcntl
import json
import os
import random
import re
import subprocess
import sys
import time
from datetime import datetime

OK, GENERIC, NO_DEVICE, LOCKED, NOT_FOREGROUND, NOT_FOUND, BUSY = 0, 1, 2, 3, 4, 5, 6


def emit(obj, code=OK):
    print(json.dumps(obj, ensure_ascii=False))
    return code


# ---------------------------------------------------------------------------
# Host-side script plumbing (business-free): JSON state, JSONL logs, leases.
# Every script pack needs these; they live here so business packs stop
# re-implementing them. Nothing in this section knows about any app.
# ---------------------------------------------------------------------------

def load_json_file(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {} if default is None else default


def atomic_write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def append_jsonl(path, rec):
    rec = dict(rec)
    rec.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return rec


def emit_logged(rec, code=OK, log_path=None):
    """Print one JSON line; optionally append the same record to a JSONL log."""
    rec = dict(rec)
    rec.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    if log_path:
        append_jsonl(log_path, rec)
    print(json.dumps(rec, ensure_ascii=False), flush=True)
    return code


class LeaseBusy(Exception):
    pass


class FileLease:
    """Exclusive flock lease with a holder sidecar JSON, for script packs.

    ``busy_check`` is an optional callable returning True when an outer
    orchestrator (e.g. Artemis) already holds the device; the lease then
    refuses with LeaseBusy instead of taking the device. ``skip_busy_check``
    lets that orchestrator declare it already holds the lock for us.
    """

    def __init__(self, path, holder, busy_check=None, skip_busy_check=False):
        self.path = path
        self.holder_path = path + ".json"
        self.holder = holder
        self.busy_check = busy_check
        self.skip_busy_check = skip_busy_check
        self._fh = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._fh = open(self.path, "a+")
        try:
            fcntl.flock(self._fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._fh.close(); self._fh = None
            raise LeaseBusy("script lease held")
        if not self.skip_busy_check and self.busy_check is not None:
            try:
                busy = self.busy_check()
            except Exception:
                busy = False
            if busy:
                fcntl.flock(self._fh, fcntl.LOCK_UN); self._fh.close(); self._fh = None
                raise LeaseBusy("device busy (orchestrator)")
        with open(self.holder_path, "w", encoding="utf-8") as f:
            json.dump({"holder": self.holder, "pid": os.getpid(), "ts": time.time()}, f)
        return self

    def __exit__(self, *exc):
        try:
            os.remove(self.holder_path)
        except OSError:
            pass
        if self._fh:
            fcntl.flock(self._fh, fcntl.LOCK_UN)
            self._fh.close()
        return False


def lease_holder(path):
    if not os.path.exists(path + ".json"):
        return None
    data = load_json_file(path + ".json", default=None)
    return data if isinstance(data, dict) and data else None


def _adb_base(serial=None):
    return ["adb", "-s", serial] if serial else ["adb"]


def adb(serial, *args, timeout=30):
    return subprocess.run(_adb_base(serial) + list(args),
                          capture_output=True, text=True, timeout=timeout)


def shell(serial, cmd, timeout=30):
    r = adb(serial, "shell", cmd, timeout=timeout)
    return (r.stdout or "") if r.returncode == 0 else ""


def devices():
    r = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=15)
    out = []
    for line in (r.stdout or "").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) == 2:
            out.append((parts[0], parts[1]))
    return out


def resolve_serial(explicit=None):
    if explicit:
        return explicit
    env = os.environ.get("ARTEMIS_DEVICE_SERIAL", "").strip()
    if env:
        return env
    online = [s for s, st in devices() if st == "device"]
    return online[0] if online else None


def online(serial, heal=True):
    if (serial, "device") in devices():
        return True
    if not heal:
        return False
    subprocess.run(["adb", "reconnect", "offline"], capture_output=True, timeout=20)
    time.sleep(2)
    if (serial, "device") in devices():
        return True
    subprocess.run(["adb", "kill-server"], capture_output=True, timeout=20)
    time.sleep(1)
    subprocess.run(["adb", "start-server"], capture_output=True, timeout=30)
    time.sleep(2)
    return (serial, "device") in devices()


def locked(serial):
    return "mDreamingLockscreen=true" in shell(serial, "dumpsys window | grep mDreamingLockscreen")


def focus_pkg(serial):
    m = re.search(r"mCurrentFocus=Window\{[^}]*\s([\w.]+)/", shell(serial, "dumpsys window | grep mCurrentFocus"))
    return m.group(1) if m else None


def unlock(serial, pin=None):
    pin = pin if pin is not None else os.environ.get("ARTEMIS_UNLOCK_PIN", "").strip()
    for _ in range(3):
        adb(serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
        time.sleep(1.0)
        adb(serial, "shell", "wm", "dismiss-keyguard")
        time.sleep(1.0)
        adb(serial, "shell", "input", "swipe", "540", "1800", "540", "700", "280")
        time.sleep(1.2)
        if pin:
            adb(serial, "shell", "input", "text", pin)
            adb(serial, "shell", "input", "keyevent", "KEYCODE_ENTER")
            time.sleep(1.5)
        if not locked(serial):
            return True
    return not locked(serial)


def _pin_keyevent_codes(pin):
    """Map digit PIN to Android keycodes (KEYCODE_0=7 … KEYCODE_9=16).

    Passing the digit character itself (e.g. keyevent 8) is wrong: code 8 is
    KEYCODE_1, so PIN 888888 would type 111111.
    """
    return [str(7 + int(d)) for d in str(pin)]


def _dismiss_proximity_guide(serial, presses=4):
    raw = shell(serial, "dumpsys window | grep mCurrentFocus")
    if "ScreenOnProximitySensorGuide" not in (raw or ""):
        return False
    for _ in range(presses):
        adb(serial, "shell", "input", "keyevent", "KEYCODE_BACK")
        time.sleep(0.8)
    return True


def keep_awake(serial):
    """Prefer USB-scoped stay-on while plugged; nudge the display awake.

    Mirrors Artemis awake_service policy: ``svc power stayon usb`` (setting=2)
    so the screen stays on over USB without fighting AC/wireless user prefs.
    Also fires a no-op keyevent so hosts that fall back to heartbeat still
    refresh the display timeout. MIUI often leaves ``mStayOn=false`` even when
    the setting is 2 — stretch ``screen_off_timeout`` as a fallback so the
    panel does not drop to sleep between script ticks. Returns True when the
    stay-on bit looks set.
    """
    if not serial:
        return False
    shell(serial, "svc power stayon usb")
    # 30 minutes — enough to bridge rest windows / segment gaps while plugged.
    shell(serial, "settings put system screen_off_timeout 1800000")
    adb(serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
    _dismiss_proximity_guide(serial)
    # Belt-and-suspenders for MIUI builds that ignore svc stayon briefly.
    adb(serial, "shell", "input", "keyevent", "KEYCODE_UNKNOWN")
    try:
        value = int((shell(serial, "settings get global stay_on_while_plugged_in") or "").strip() or "-1")
    except ValueError:
        value = -1
    # 1=AC 2=USB 4=wireless; usb stayon should yield 2 (or a mask including it).
    return value == 2 or bool(value & 2)


def unlock_with(serial, pin=None, strategies=None, swipe=None, attempts=3):
    """Parameterized unlock: run named strategies until the keyguard is gone.

    Strategies: wake / keyguard / swipe / pin / menu. A digit-only PIN is
    typed as keyevents (KEYCODE_0..9); if still locked, text injection is
    tried as a fallback. Non-digit PINs use text injection only.
    """
    pin = pin if pin is not None else os.environ.get("ARTEMIS_UNLOCK_PIN", "").strip()
    strategies = strategies or ["wake", "keyguard", "swipe", "pin", "menu"]
    swipe = swipe or [540, 1800, 540, 700, 280]
    for _ in range(int(attempts)):
        for name in strategies:
            try:
                if name == "wake":
                    adb(serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP"); time.sleep(1.2)
                    _dismiss_proximity_guide(serial)
                elif name == "keyguard":
                    adb(serial, "shell", "wm", "dismiss-keyguard"); time.sleep(1.5)
                elif name == "swipe":
                    adb(serial, "shell", "input", "swipe", *[str(x) for x in swipe]); time.sleep(1.5)
                elif name == "pin":
                    if pin and str(pin).isdigit():
                        adb(serial, "shell", "input", "keyevent", *_pin_keyevent_codes(pin))
                        time.sleep(2.0)
                        if locked(serial):
                            # Some MIUI lock screens ignore keyevents but accept text.
                            adb(serial, "shell", "input", "text", str(pin))
                            adb(serial, "shell", "input", "keyevent", "KEYCODE_ENTER")
                            time.sleep(1.5)
                    elif pin:
                        adb(serial, "shell", "input", "text", str(pin))
                        adb(serial, "shell", "input", "keyevent", "KEYCODE_ENTER"); time.sleep(1.5)
                elif name == "menu":
                    adb(serial, "shell", "input", "keyevent", "82"); time.sleep(1.5)
            except Exception:
                pass
            if not locked(serial):
                return True
    return not locked(serial)


def ensure_ready(serial, pin=None):
    """(ok, note): online (with heal) + stay-awake + wake + unlock if needed."""
    if not serial or not online(serial):
        return False, "no_device"
    keep_awake(serial)
    time.sleep(0.5)
    if locked(serial) and not unlock_with(serial, pin):
        return False, "locked"
    return True, "ok"


def launch(serial, pkg, wait=6.0):
    shell(serial, f"am force-stop {pkg}")
    adb(serial, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(random.uniform(*wait) if isinstance(wait, (tuple, list)) else wait)
    return focus_pkg(serial) == pkg


def force_stop(serial, pkg):
    shell(serial, f"am force-stop {pkg}")


def back(serial, wait=1.0):
    adb(serial, "shell", "input", "keyevent", "KEYCODE_BACK")
    time.sleep(wait)


def home(serial, wait=1.2):
    adb(serial, "shell", "input", "keyevent", "KEYCODE_HOME")
    time.sleep(wait)
    return focus_pkg(serial)


def brightness(serial, value=None):
    """Read (value=None) or set manual brightness; returns previous level."""
    try:
        cur = shell(serial, "settings get system screen_brightness").strip()
        if value is not None:
            shell(serial, "settings put system screen_brightness_mode 0")
            shell(serial, f"settings put system screen_brightness {int(value)}")
        return int(cur) if cur.isdigit() else None
    except Exception:
        return None


def ui_dump(serial):
    shell(serial, "rm -f /sdcard/atomic_ui.xml")
    shell(serial, "uiautomator dump --compressed /sdcard/atomic_ui.xml", timeout=25)
    return shell(serial, "cat /sdcard/atomic_ui.xml", timeout=20)


def parse_nodes(xml):
    nodes = []
    for node in re.findall(r"<node[^>]*/>", xml or ""):
        tm = re.search(r'text="([^"]*)"', node)
        dm = re.search(r'content-desc="([^"]*)"', node)
        bm = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        if not bm:
            continue
        x1, y1, x2, y2 = map(int, bm.groups())
        nodes.append({
            "text": (tm.group(1) if tm else "").strip(),
            "desc": (dm.group(1) if dm else "").strip(),
            "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2,
            "bounds": [x1, y1, x2, y2],
        })
    return nodes


def find_text(serial, keywords):
    """First node whose text/desc contains any keyword (len>=2 substring ok)."""
    for n in parse_nodes(ui_dump(serial)):
        label = n["text"] or n["desc"]
        if label and any(k == label or (len(k) >= 2 and k in label) for k in keywords):
            return n
    return None


def find_in_xml(xml, keywords):
    """Like find_text but over an already-dumped hierarchy (no extra dump)."""
    if not xml:
        return None
    for n in parse_nodes(xml):
        label = n["text"] or n["desc"]
        if label and any(k == label or (len(k) >= 2 and k in label) for k in keywords):
            return n
    return None


def tap(serial, x, y, wait=1.2):
    adb(serial, "shell", "input", "tap", str(int(x)), str(int(y)))
    time.sleep(wait)


def swipe(serial, x1, y1, x2, y2, ms=300, wait=1.0):
    adb(serial, "shell", "input", "swipe", str(int(x1)), str(int(y1)),
        str(int(x2)), str(int(y2)), str(int(ms)))
    time.sleep(wait)


def screenshot(serial, path):
    with open(path, "wb") as f:
        subprocess.run(_adb_base(serial) + ["exec-out", "screencap", "-p"],
                       stdout=f, timeout=40)
    return path


def serial_arg(argv):
    """Pop an optional leading --serial X from argv; return (serial, rest)."""
    argv = list(argv)
    serial = None
    if "--serial" in argv:
        i = argv.index("--serial")
        serial = argv[i + 1] if i + 1 < len(argv) else None
        del argv[i:i + 2]
    return resolve_serial(serial), argv
