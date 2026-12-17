#!/usr/bin/env python3
"""现场就绪检查（单发）：在线自愈 -> 唤醒 -> 解锁。输出 JSON，码 0/2/3/6。"""
import sys
import core


def main():
    try:
        with core.DeviceLease("device_ready"):
            ok, note, detail = core.ensure_ready()
            code = core.OK if ok else (core.NO_DEVICE if note == "no_device" else core.LOCKED)
            return core.emit({"tool": "device_ready", "ok": ok, "note": note, **detail}, code)
    except core.LeaseBusy as e:
        return core.emit({"tool": "device_ready", "ok": False, "note": str(e)}, core.BUSY)


if __name__ == "__main__":
    sys.exit(main())
