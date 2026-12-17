#!/usr/bin/env python3
"""原子能力：设备状态（在线/锁屏/前台包名），只读。"""
import sys
import android_core as ac

def main(argv):
    serial, _ = ac.serial_arg(argv)
    if not serial:
        return ac.emit({"tool": "android.device_status", "result": "no_device"}, ac.NO_DEVICE)
    return ac.emit({"tool": "android.device_status", "result": "ok", "serial": serial,
                    "online": (serial, "device") in ac.devices(),
                    "locked": ac.locked(serial), "focus": ac.focus_pkg(serial)})

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
