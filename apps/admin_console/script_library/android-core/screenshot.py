#!/usr/bin/env python3
"""原子能力：截图到指定路径。参数：path。"""
import sys
import android_core as ac

def main(argv):
    serial, rest = ac.serial_arg(argv)
    if not rest:
        return ac.emit({"tool": "android.screenshot", "result": "usage: screenshot.py <path>"}, ac.GENERIC)
    p = ac.screenshot(serial, rest[0])
    return ac.emit({"tool": "android.screenshot", "result": "ok", "path": p})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
