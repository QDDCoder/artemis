#!/usr/bin/env python3
"""原子能力：启动指定包名的 App 并确认前台。参数：package。"""
import sys
import android_core as ac

def main(argv):
    serial, rest = ac.serial_arg(argv)
    if not rest:
        return ac.emit({"tool": "android.launch_app", "result": "usage: launch_app.py <package>"}, ac.GENERIC)
    ok, note = ac.ensure_ready(serial)
    if not ok:
        return ac.emit({"tool": "android.launch_app", "result": note}, ac.NO_DEVICE if note == "no_device" else ac.LOCKED)
    good = ac.launch(serial, rest[0])
    return ac.emit({"tool": "android.launch_app", "result": "ok" if good else "not_foreground",
                    "package": rest[0], "focus": ac.focus_pkg(serial)},
                   ac.OK if good else ac.NOT_FOREGROUND)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
