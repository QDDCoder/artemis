# 金币农场 · 日程（2026-12-10 v2）

单设备顺序：**priority 越大越先**；同 priority 按 `next_run_at` 先后。设备忙则 **保持 due**，下一 tick（15s）重试。

| 时段 | 任务 | priority | 时长约束 |
|------|------|----------|----------|
| 01:35 | 金币快照 OCR | 10 | script ≤15min |
| 04:00 / 05:00 / 06:00 | 晨间 pro（抖音/百度/头条） | 16 | **≤60min/App** |
| 08:32 工作日 | 钉钉 **上班**（先 `stop all` 抢占） | 20 | flash |
| 08:30–08:40 等 | **rest**（白天 tick 让行） | — | — |
| 07:30–20:00 等 | **白天 tick**：3:2:1 连续纯刷 + vLLM（每 12 条） | 0 | 上一单元结束立刻下一单元；脉冲仅开箱/短广告 |
| 18:02 工作日 | 钉钉 **下班**（先抢占） | 20 | flash |
| 18:00–18:10 | **rest** | — | — |
| **20:00 / 21:00 / 22:00** | 晚间吃满 pro（抖音→百度→头条 **各 1h**） | 15 | **≤60min/App** |

**白天**：`daytime_tick` 内循环 → `brush_one`（gap 4–14s）；**每 12 条** vLLM；交棒后 **pro 脉冲**（段内最多 2 次，脉冲墙钟扣进 `unit_minutes`）；脉冲后 vLLM 确认推荐流+warm 续刷。interval **1min** 仅作崩溃唤醒。晨/晚 `pro_session` 记 session OCR。

**静默**（不跑白天 tick）：晨间 04:00–07:30、晚间吃满 20:00–01:30、打卡 rest 窗。

重启后执行 `seed_automations.py` 以重算 `next_run_at` 并套用最新 goal。

**vLLM**：`coin-farm/llm.env`（已从 Artemis 根 `.env` + `artemis.jsonc` default 同步；见 `llm.env.example`），或 `config.daytime.openai_base_url` / `vllm_model`。巡检启动时自动加载 `llm.env`。