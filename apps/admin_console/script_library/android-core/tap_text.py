#!/usr/bin/env python3
"""原子能力：按文字找节点并点击。参数：关键词（可多个，任一命中）。"""
import sys
import android_core as ac

def main(argv):
    serial, rest = ac.serial_arg(argv)
    if not rest:
        return ac.emit({"tool": "android.tap_text", "result": "usage: tap_text.py <text...>"}, ac.GENERIC)
    hit = ac.find_text(serial, rest)
    if not hit:
        return ac.emit({"tool": "android.tap_text", "result": "not_found", "keywords": rest}, ac.NOT_FOUND)
    ac.tap(serial, hit["cx"], hit["cy"])
    return ac.emit({"tool": "android.tap_text", "result": "ok", "tapped": hit["text"] or hit["desc"],
                    "x": hit["cx"], "y": hit["cy"], "focus": ac.focus_pkg(serial)})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
