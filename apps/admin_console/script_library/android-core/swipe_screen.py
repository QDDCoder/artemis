#!/usr/bin/env python3
"""原子能力：滑动。参数：up|down|left|right，或 x1 y1 x2 y2 [ms]。"""
import sys
import android_core as ac

DIRS = {"up": (540, 1900, 540, 650, 300), "down": (540, 650, 540, 1900, 300),
        "left": (900, 1200, 200, 1200, 300), "right": (200, 1200, 900, 1200, 300)}

def main(argv):
    serial, rest = ac.serial_arg(argv)
    if not rest:
        return ac.emit({"tool": "android.swipe", "result": "usage: swipe_screen.py <up|down|left|right|x1 y1 x2 y2 [ms]>"}, ac.GENERIC)
    if rest[0] in DIRS:
        x1, y1, x2, y2, ms = DIRS[rest[0]]
    elif len(rest) >= 4:
        x1, y1, x2, y2 = map(int, rest[:4]); ms = int(rest[4]) if len(rest) > 4 else 300
    else:
        return ac.emit({"tool": "android.swipe", "result": "bad_args"}, ac.GENERIC)
    ac.swipe(serial, x1, y1, x2, y2, ms)
    return ac.emit({"tool": "android.swipe", "result": "ok", "focus": ac.focus_pkg(serial)})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
