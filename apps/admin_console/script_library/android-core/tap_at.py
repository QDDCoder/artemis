#!/usr/bin/env python3
"""原子能力：点击坐标。参数：x y。"""
import sys
import android_core as ac

def main(argv):
    serial, rest = ac.serial_arg(argv)
    if len(rest) < 2:
        return ac.emit({"tool": "android.tap_at", "result": "usage: tap_at.py <x> <y>"}, ac.GENERIC)
    ac.tap(serial, int(rest[0]), int(rest[1]))
    return ac.emit({"tool": "android.tap_at", "result": "ok", "focus": ac.focus_pkg(serial)})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
