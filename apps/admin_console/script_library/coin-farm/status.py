#!/usr/bin/env python3
"""只读状态探针（不点屏、不自愈、不拉救援）：给编排层秒判当前能不能下发。"""
import subprocess
import sys
from datetime import datetime

import core


def _children():
    try:
        out = subprocess.run(["bash", "-lc",
                              "ps -ef | grep -E '[b]rush_one.py|[d]aytime_tick.py|[s]napshot.py'"],
                             capture_output=True, text=True, timeout=15).stdout
        return [l.strip() for l in out.split("\n") if l.strip()]
    except Exception:
        return []


def main():
    s = core.serial()
    listed = core._adb_devices()
    busy, devs = core.artemis_busy()
    st = core.load_state()
    rec = {
        "tool": "status",
        "serial": s,
        "adb_online": (s + "\tdevice") in listed,
        "focus": core.focus_pkg(s) if (s + "\tdevice") in listed else "",
        "artemis_busy": busy,
        "lease_holder": core.lease_holder(),
        "script_children": _children(),
        "last_app": st.get("last_app"),
        "last_result": st.get("last_result"),
        "day_unit_idx": st.get("day_unit_idx"),
        "last_daytime": st.get("last_daytime"),
        "snapshot_date": st.get("snapshot_date"),
    }
    try:  # 收益摘要（纯读账本文件，失败不影响探针）
        import revenue
        view = revenue.compute_view()
        rec["revenue_today_yuan"] = view["today_value_yuan"]
        rec["revenue_today_coins"] = view["today_coins"]
        rec["revenue_total_yuan"] = view["total_value_yuan_since_first_reading"]
        rec["balances"] = {a: {"coins": v["coins"], "cash_yuan": v["cash_yuan"]}
                           for a, v in view["apps"].items()}
    except Exception as e:
        rec["revenue_error"] = type(e).__name__
    return core.emit(rec, core.OK)


if __name__ == "__main__":
    sys.exit(main())
