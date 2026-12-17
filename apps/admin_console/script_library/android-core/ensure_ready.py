#!/usr/bin/env python3
"""原子能力：设备自检自愈（adb 自愈阶梯 + 唤醒 + PIN 解锁），不打开任何 App。"""
import sys
import android_core as ac

def main(argv):
    serial, _ = ac.serial_arg(argv)
    ok, note = ac.ensure_ready(serial)
    code = ac.OK if ok else (ac.NO_DEVICE if note == "no_device" else ac.LOCKED)
    return ac.emit({"tool": "android.ensure_ready", "result": note, "serial": serial,
                    "focus": ac.focus_pkg(serial) if serial else None}, code)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
