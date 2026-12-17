#!/usr/bin/env python3
"""收益记账（记录 + 查看）：revenue.py [--record [app|all]]

为什么不用 UI 节点读数：校准实测（2026-12-03）5 个 App 的金币页余额
要么是滚动数字动画（快手，节点里是竖排数字条）、要么是 WebView 画布
（抖音/头条/番茄，节点几乎为空）。但截图上金币+现金都清楚显示在顶部，
故读数链 = 进金币页截图 -> 裁顶部余额区 -> 本地 OCR（RapidOCR） ->
 标签就近匹配解析。页面显示现金就记现金（App 自行折算最准），金币
部分按 config.revenue.coins_per_yuan 估值并标注 est。

可靠性约定（金额不许猜）：
- 同一页连拍两张 OCR，两次结果一致才落账；不一致/OCR 不可用/解析
  不出 -> coins/cash 记 null、source 标明原因，截图保留供人工看。
- 只读：除了进金币页的既有 earn_taps 导航，不点任何领取/按钮。

数据：logs/revenue.jsonl（每次读数一条）、state.balances（最新余额）。
查看（默认，无设备）：今日收益 = 各 App 当前总估值 - 今日基线
（昨日最后一次读数；无昨日基线则以今日首次读数为基线、当日收益
从下一次读数起算）；累计 = 自首次记账以来总估值增量。提现会让
估值下降并冲减收益，本系统红线不提现，故不单独处理。
"""
import os
import re
import sys
import time
from datetime import datetime

import core

READINGS = os.path.join(core.DATA_DIR, "logs", "revenue.jsonl")
OCR_TOP_FRACTION = 0.22

_engine = None


def _ocr_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def _ocr_texts(image_path):
    """OCR 一张图，返回 [(text, cx, cy, conf)]（坐标为原图像素）。"""
    from PIL import Image
    img = Image.open(image_path)
    w, h = img.size
    top = img.crop((0, 0, w, int(h * OCR_TOP_FRACTION))).resize(
        (w * 2, int(h * OCR_TOP_FRACTION) * 2))
    tmp = image_path + ".top.png"
    top.save(tmp)
    try:
        result, _ = _ocr_engine()(tmp)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    out = []
    for box, text, conf in (result or []):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        out.append((str(text), sum(xs) / len(xs) / 2, sum(ys) / len(ys) / 2,
                    float(conf)))
    return out


_NUM_INT = re.compile(r"^\d{1,9}$")
_NUM_DEC = re.compile(r"^\d+\.\d{1,2}$")


def _clean(text):
    return text.replace(",", "").replace("，", "").replace(" ", "").strip()


def parse_balances(texts):
    """从 OCR 文本框里按标签就近原则解析 (coins, cash_yuan)。

    标签框（我的金币/金币收益/金币、金币现金同理）附近最近的纯数字框
    即余额；同框带数字的（如 '金币收益11815'）优先直接抽取。
    """
    # 说明性文字不是余额标签（校准踩过：'金币0点自动兑换现金' 的 0 是整点）
    def is_label(t, keys):
        return any(k in t for k in keys) and not any(
            b in t for b in ("自动", "兑换", "延迟", "待领取", "可领"))

    coins = cash = None
    # 1) 同框直抽（只认明确的收益/我的标签）
    for text, _x, _y, _c in texts:
        t = _clean(text)
        if coins is None:
            m = re.fullmatch(r"金币(\d{1,9})", t)  # 如头条 '金币0'
            if m:
                coins = int(m.group(1))
        if cash is None:
            m = re.fullmatch(r"现金(\d+(?:\.\d{1,2})?)", t)
            if m:
                cash = float(m.group(1))
        if coins is None and is_label(t, ["金币收益", "我的金币"]):
            m = re.search(r"(?:金币收益|我的金币)[^\d]{0,3}(\d{1,9})", t)
            if m:
                coins = int(m.group(1))
        if cash is None and is_label(t, ["现金收益", "我的现金"]):
            m = re.search(r"(?:现金收益|我的现金)[^\d]{0,3}(\d+\.\d{1,2})", t)
            if m:
                cash = float(m.group(1))
    # 2) 标签就近
    def nearest(label_keys, pattern):
        labels = [(x, y) for t, x, y, _c in texts
                  if is_label(_clean(t), label_keys)]
        nums = [(x, y, t) for t, x, y, _c in texts if pattern.match(_clean(t))]
        best = None
        for lx, ly in labels:
            for x, y, t in nums:
                d = ((x - lx) ** 2 + (y - ly) ** 2) ** 0.5
                if best is None or d < best[0]:
                    best = (d, t)
        return best[1] if best else None

    coin_keys = ["金币收益", "我的金币", "金币"]
    cash_keys = ["现金收益", "我的现金", "现金", "提现"]
    if coins is None:
        v = nearest(coin_keys, _NUM_INT)
        if v is not None:
            coins = int(_clean(v))
    if cash is None:
        v = nearest(cash_keys, _NUM_DEC)
        if v is not None:
            cash = float(_clean(v))
        else:  # 现金显示整数（如番茄 0）
            v = nearest(cash_keys, _NUM_INT)
            if v is not None:
                cash = float(_clean(v))
    return coins, cash


def read_balance(s, app, cfg=None):
    """已在设备前：打开金币页，双拍 OCR，一致才认。返回 reading dict。"""
    cfg = cfg or core.CFG
    a = cfg["apps"][app]
    core.launch(s, a["pkg"], wait=(8, 10))
    for (x, y) in a.get("earn_taps", []):
        core.tap(s, x, y, wait=5)
    time.sleep(2)
    reads = []
    shot = ""
    for i in range(2):
        shot = core.screenshot(s, f"rev_{app}_{int(time.time())}", subdir="revenue")
        try:
            reads.append(parse_balances(_ocr_texts(shot)))
        except ImportError:
            return {"app": app, "app_label": a["label"], "coins": None,
                    "cash_yuan": None, "source": "ocr_unavailable",
                    "screenshot": shot}
        except Exception as e:
            return {"app": app, "app_label": a["label"], "coins": None,
                    "cash_yuan": None, "source": f"ocr_error:{type(e).__name__}",
                    "screenshot": shot}
        if i == 0:
            time.sleep(1.2)
    (c1, m1), (c2, m2) = reads
    agreed = (c1 == c2 and m1 == m2 and c1 is not None)
    return {"app": app, "app_label": a["label"],
            "coins": c1 if agreed else None,
            "cash_yuan": m1 if agreed else None,
            "source": "ocr" if agreed else "ocr_disagree",
            "ocr_reads": [reads[0], reads[1]],
            "screenshot": shot}


def value_yuan(reading, cfg=None):
    """总估值 = 页面现金 + 金币/汇率（金币部分为估算）。缺现金按 0 计。"""
    cfg = cfg or core.CFG
    coins, cash = reading.get("coins"), reading.get("cash_yuan")
    if coins is None and cash is None:
        return None
    rate = float(cfg.get("revenue", {}).get("coins_per_yuan", {}).get(
        reading["app"], 10000))
    return round((cash or 0.0) + (coins or 0) / rate, 4)


def append_reading(reading):
    reading = dict(reading)
    reading["value_yuan"] = value_yuan(reading)
    reading.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    reading["date"] = reading["ts"][:10]
    core.append_jsonl(READINGS, reading)
    st = core.load_state()
    st.setdefault("balances", {})[reading["app"]] = {
        "coins": reading.get("coins"), "cash_yuan": reading.get("cash_yuan"),
        "value_yuan": reading["value_yuan"], "ts": reading["ts"],
        "source": reading.get("source")}
    core.save_state(st)
    return reading


def record_apps(apps, holder="revenue"):
    """拿租约逐个读数（已持有租约/已在金币页的调用方不要走这里）。"""
    cfg = core.CFG
    s = core.serial(cfg)
    out = []
    try:
        lease = core.DeviceLease(holder)
        lease.__enter__()
    except core.LeaseBusy as e:
        return [{"app": a, "source": f"busy:{e}", "coins": None,
                 "cash_yuan": None} for a in apps]
    try:
        ok, note, _ = core.ensure_ready(s, cfg)
        if not ok:
            return [{"app": a, "source": f"not_ready:{note}", "coins": None,
                     "cash_yuan": None} for a in apps]
        for app in apps:
            try:
                reading = append_reading(read_balance(s, app, cfg))
            except Exception as e:
                reading = {"app": app, "source": f"error:{type(e).__name__}",
                           "coins": None, "cash_yuan": None}
            out.append(reading)
            try:
                core.shell(s, "am force-stop " + cfg["apps"][app]["pkg"])
            except Exception:
                pass
            time.sleep(1)
        return out
    finally:
        lease.__exit__()


def load_readings():
    rows = []
    try:
        with open(READINGS, encoding="utf-8") as f:
            for line in f:
                try:
                    import json
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except OSError:
        pass
    return [r for r in rows if r.get("value_yuan") is not None]


def compute_view(today=None):
    today = today or datetime.now().date().isoformat()
    cfg = core.CFG
    by_app = {}
    for r in load_readings():
        by_app.setdefault(r["app"], []).append(r)
    apps, tot_today, tot_all, tot_coins_today = {}, 0.0, 0.0, 0
    for app, rows in by_app.items():
        rows.sort(key=lambda r: r["ts"])
        first = rows[0]
        todays = [r for r in rows if r["date"] == today]
        before = [r for r in rows if r["date"] < today]
        baseline = before[-1] if before else (todays[0] if todays else first)
        current = todays[-1] if todays else rows[-1]
        d_value = round(current["value_yuan"] - baseline["value_yuan"], 4) \
            if todays else 0.0
        d_coins = (current.get("coins") or 0) - (baseline.get("coins") or 0) \
            if todays else 0
        apps[app] = {
            "label": cfg["apps"].get(app, {}).get("label", app),
            "coins": current.get("coins"), "cash_yuan": current.get("cash_yuan"),
            "value_yuan": current["value_yuan"],
            "today_value_yuan": d_value, "today_coins": d_coins,
            "readings_today": len(todays),
            "stale": not bool(todays), "ts": current["ts"]}
        tot_today += d_value
        tot_coins_today += d_coins
        tot_all += current["value_yuan"] - first["value_yuan"]
    return {"tool": "revenue", "date": today, "apps": apps,
            "today_value_yuan": round(tot_today, 4),
            "today_coins": tot_coins_today,
            "total_value_yuan_since_first_reading": round(tot_all, 4),
            "note": "金额=页面现金+金币按config汇率估值; 今日以昨日末读数为基线, 无基线App从今日首读数起算"}


def main(argv):
    if argv and argv[0] == "--record":
        target = argv[1] if len(argv) > 1 else "all"
        apps = list(core.CFG["apps"].keys()) if target == "all" \
            else [target]
        unknown = [a for a in apps if a not in core.CFG["apps"]]
        if unknown:
            return core.emit({"tool": "revenue", "result": f"unknown_app:{unknown}"},
                             core.GENERIC)
        readings = record_apps(apps)
        view = compute_view()
        view["recorded"] = readings
        code = core.OK if any(r.get("coins") is not None or
                               r.get("cash_yuan") is not None
                               for r in readings) else core.GENERIC
        return core.emit(view, code, core.RUN_LOG)
    return core.emit(compute_view(), core.OK)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
