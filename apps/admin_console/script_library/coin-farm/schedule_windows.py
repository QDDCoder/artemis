"""每日时间窗：高价值 Artemis 与钉钉打卡时段内，分段脚本主动让行。"""
from __future__ import annotations

from datetime import datetime, time


def _in_range(now: time, start: time, end: time) -> bool:
    if start <= end:
        return start <= now < end
    # 跨午夜，如 20:00–01:30
    return now >= start or now < end


def rest_block(cfg, minutes_needed: float):
    """在休息窗内、或 minutes_needed 分钟内进入休息窗时返回窗结束时间。"""
    now = datetime.now()
    for start_s, end_s in cfg.get("rest", []):
        sh, sm = map(int, start_s.split(":"))
        eh, em = map(int, end_s.split(":"))
        start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
        end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
        if start <= now < end:
            return end
        if now < start and (start - now).total_seconds() <= minutes_needed * 60:
            return end
    return None


def in_quiet_for_segment(now: datetime | None = None) -> tuple[bool, str]:
    """高价值/打卡时段不跑白天 tick。返回 (是否静默, 原因简述)。"""
    now = now or datetime.now()
    t = now.time()
    windows: list[tuple[str, time, time]] = [
        ("晨间签到", time(4, 0), time(7, 30)),
        ("上班打卡窗", time(8, 15), time(8, 55)),
        ("下班打卡窗", time(17, 50), time(18, 25)),
        ("晚间吃满", time(20, 0), time(1, 30)),
    ]
    for label, start, end in windows:
        if _in_range(t, start, end):
            return True, label
    return False, ""