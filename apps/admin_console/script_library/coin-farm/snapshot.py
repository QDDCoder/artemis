#!/usr/bin/env python3
"""每日金币页快照 + 收益日结（单发）：5 个 App 依次进赚钱页截图并 OCR 读余额落账。

截图存 logs/daily/ 供人工对账；余额读数走 revenue.read_balance
（双拍 OCR 一致才认，读数规则见 revenue.py），结果 append 到
logs/revenue.jsonl 并更新 state.balances —— 这是收益账的每日权威
基线。金额仍以截图为准：读错/读不到时 source 会标明，人工看图改账。
"""
import sys
import time
from datetime import datetime

import core
import revenue


def main(only=None):
    cfg = core.CFG
    s = core.serial(cfg)
    try:
        lease = core.DeviceLease("snapshot"); lease.__enter__()
    except core.LeaseBusy as e:
        return core.emit({"tool": "snapshot", "result": "busy", "note": str(e)}, core.BUSY)
    try:
        ok, note, _ = core.ensure_ready(s, cfg)
        if not ok:
            return core.emit({"tool": "snapshot", "result": note}, core.NO_DEVICE, core.RUN_LOG)
        apps = [only] if only in cfg["apps"] else list(cfg["apps"].keys())
        shots, balances = {}, {}
        for app in apps:
            try:
                reading = revenue.append_reading(revenue.read_balance(s, app, cfg))
                shots[app] = reading.get("screenshot")
                balances[app] = {"coins": reading.get("coins"),
                                 "cash_yuan": reading.get("cash_yuan"),
                                 "source": reading.get("source")}
                # 日结截图另存一份到 daily/（与历史命名一致，供人工翻图）
                import os
                import shutil
                daily = os.path.join(
                    core.DATA_DIR, "logs", "daily",
                    f"{datetime.now().date().isoformat()}_{app}.png")
                os.makedirs(os.path.dirname(daily), exist_ok=True)
                if reading.get("screenshot") and os.path.exists(reading["screenshot"]):
                    shutil.copyfile(reading["screenshot"], daily)
                shots[app] = daily
            except Exception as e:
                shots[app] = f"ERR:{type(e).__name__}"
                balances[app] = {"source": f"error:{type(e).__name__}"}
            try:
                core.shell(s, "am force-stop " + cfg["apps"][app]["pkg"])
            except Exception:
                pass
            time.sleep(2)
        st = core.load_state(); st["snapshot_date"] = str(datetime.now().date()); core.save_state(st)
        return core.emit({"tool": "snapshot", "result": "ok", "shots": shots,
                          "balances": balances}, core.OK, core.RUN_LOG)
    finally:
        lease.__exit__()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
