#!/usr/bin/env python3
"""段内视觉巡检：压缩截图 → OpenAI 兼容 vLLM → 结构化建议。"""
from __future__ import annotations

import base64
import io
import json
import os
import time
import urllib.error
import urllib.request

import core

SUP_LOG = os.path.join(core.DATA_DIR, "logs", "supervisor.jsonl")
_ENV_LOADED = False


def _load_local_llm_env() -> None:
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True
    here = os.path.dirname(os.path.abspath(__file__))
    artemis_root = os.path.abspath(os.path.join(here, "..", "..", "..", ".."))
    for path in (
        os.path.join(here, "llm.env"),
        os.path.join(artemis_root, ".env"),
    ):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, _, v = line.partition("=")
                    k, v = k.strip(), v.strip()
                    if k and k not in os.environ:
                        os.environ[k] = v
        except OSError:
            pass

_SYSTEM = """你是金币农场日班巡检员。根据手机截图判断：纯刷流脚本是否应停下，把「开箱/点领取/短激励广告」交给 Artemis。
只输出一行 JSON，不要 markdown：
{"scene":"pure_feed|earn_overlay|task_center|chest_ready|reward_popup|ad_playing|task_feed_video|stuck_same_frame|wrong_app|asleep",
"action":"continue_feed|need_high_yield|stuck_feed|dismiss_popup",
"confidence":0.0-1.0,"reason":"简短中文"}
规则：
- need_high_yield：仅当明确可点「开宝箱」、待领取/开心收下/立即领取、或「看广告得金币/激励视频」入口（短广告由 Artemis 点）。
- continue_feed：首页推荐流刷视频；任务页里只是上滑看短视频计时长、宝箱已开完只剩看视频 → 交给刷流脚本，不要叫 Artemis 代刷长视频。
- stuck_feed：上滑多次后画面几乎不变、卡在非推荐页/加载失败/同一弹窗反复出现，且没有可领宝箱/领取按钮；应结束本段刷流（与 need_high_yield 互斥，有宝箱入口一律 need_high_yield）。
- dismiss_popup：非领奖励的挡屏（关闭/我知道了）且可继续刷流。
 mere 金币字样在推荐流上仍 continue_feed。confidence<0.65 时倾向 continue_feed。"""


def _jpeg_b64(image_path: str, max_width: int = 640, quality: int = 72) -> str:
    from PIL import Image
    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    if w > max_width:
        h = int(h * max_width / w)
        w = max_width
        img = img.resize((w, h))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def _cfg():
    return (core.CFG.get("daytime") or {})


def inspect(serial: str, app: str, image_path: str) -> dict:
    _load_local_llm_env()
    dt = _cfg()
    model = dt.get("vllm_model") or os.environ.get("COIN_FARM_VLLM_MODEL", "")
    base = (dt.get("openai_base_url") or os.environ.get("OPENAI_BASE_URL", "")).rstrip("/")
    key = os.environ.get("OPENAI_API_KEY", "none")
    label = core.CFG["apps"].get(app, {}).get("label", app)
    t0 = time.time()
    out = {
        "tool": "screen_supervisor",
        "app": app,
        "screenshot": image_path,
        "action": "continue_feed",
        "scene": "unknown",
        "confidence": 0.0,
        "reason": "",
        "latency_ms": 0,
        "model": model,
    }
    if not base or not model:
        out["reason"] = "vllm_not_configured"
        out["source"] = "skip"
        core.append_jsonl(SUP_LOG, out)
        return out
    try:
        b64 = _jpeg_b64(image_path, int(dt.get("jpeg_max_width", 640)),
                        int(dt.get("jpeg_quality", 72)))
    except Exception as e:
        out["reason"] = f"jpeg_error:{type(e).__name__}"
        core.append_jsonl(SUP_LOG, out)
        return out
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": f"当前 App：{label}（{app}）。请判断。"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]},
        ],
        "max_tokens": 256,
        "temperature": 0.1,
    }
    chat_url = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
    req = urllib.request.Request(
        chat_url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=float(dt.get("vllm_timeout_seconds", 45))) as r:
            data = json.loads(r.read().decode())
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        text = text.strip()
        if "```" in text:
            text = text.split("```")[-1].strip()
        parsed = json.loads(text)
        out.update({
            "scene": parsed.get("scene", "unknown"),
            "action": parsed.get("action", "continue_feed"),
            "confidence": float(parsed.get("confidence") or 0),
            "reason": str(parsed.get("reason", ""))[:200],
            "source": "vllm",
        })
    except urllib.error.HTTPError as e:
        out["reason"] = f"http_{e.code}"
        out["source"] = "error"
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        out["reason"] = f"parse_error:{type(e).__name__}"
        out["source"] = "error"
    except Exception as e:
        out["reason"] = f"error:{type(e).__name__}"
        out["source"] = "error"
    out["latency_ms"] = int((time.time() - t0) * 1000)
    core.append_jsonl(SUP_LOG, out)
    return out


def vllm_answered(result: dict) -> bool:
    return result.get("source") == "vllm"


def need_high_yield_confident(result: dict) -> bool:
    dt = _cfg()
    return (
        result.get("action") == "need_high_yield"
        and float(result.get("confidence") or 0) >= float(dt.get("min_confidence", 0.72))
    )


def stuck_feed_confident(result: dict) -> bool:
    dt = _cfg()
    return (
        result.get("action") == "stuck_feed"
        and float(result.get("confidence") or 0) >= float(dt.get("min_confidence", 0.72))
    )


def should_escalate(result: dict, *, strikes: int, required_strikes: int | None = None) -> bool:
    """Patrol 用累计 strikes；误入赚钱页等单次截图用 required_strikes=1。"""
    dt = _cfg()
    req = int(dt.get("confirm_triggers", 2)) if required_strikes is None else required_strikes
    return need_high_yield_confident(result) and strikes >= req


def should_abort_stuck(result: dict, *, strikes: int, required_strikes: int | None = None) -> bool:
    dt = _cfg()
    req = int(dt.get("confirm_triggers", 2)) if required_strikes is None else required_strikes
    return stuck_feed_confident(result) and strikes >= req