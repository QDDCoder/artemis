#!/usr/bin/env python3
"""原子能力：回桌面。"""
import sys
import android_core as ac

def main(argv):
    serial, _ = ac.serial_arg(argv)
    ac.adb(serial, "shell", "input", "keyevent", "KEYCODE_HOME")
    import time; time.sleep(1.2)
    return ac.emit({"tool": "android.go_home", "result": "ok", "focus": ac.focus_pkg(serial)})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
