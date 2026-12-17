# Artemis 自动化：四类任务与脚本库

自动化（automations）现在按**执行方式**分三类、按**触发方式**正交组合：

| 执行方式（action） | UI 叫法 | 适用 | 成本 |
|---|---|---|---|
| `script` | 脚本 · 固定任务 | 已验证、步骤固定的主机脚本（本目录的脚本库） | 零 LLM，最便宜最稳 |
| `goal` + `flash` | 智能体 · 单链任务 | 一条动作链能完成的复杂任务（签到、领档、找入口） | 本地模型回合 |
| `goal` + `pro` | 智能体 · 编排任务 | 需要先规划再分步执行、带验收的多步任务 | 最高，走 Planner→Operator→Checker |

触发方式不变：`daily`（定时）、`interval`（间隔）、`watch`（只读探针）、`notification`（通知）、`app_alive`（保活）。
“事件守卫”= `watch`/`notification`/`app_alive` 触发 + 任一执行方式。

## 脚本库（script_library）

调度器只能运行脚本库里**已登记**的脚本，API 永远收不到任意 shell 字符串。

- 发现根目录：`$ARTEMIS_SCRIPT_DIRS`（冒号分隔）优先；默认 `apps/admin_console/script_library/` 与 `~/.local/share/artemis/script_library/`。
- 每个包一个目录，内放 `artemis-script.json`：可以是单个脚本对象，也可以是 `{"scripts": [...]}` 一包多脚本。
- 字段：`id`（唯一，如 `coin-farm/ads-one`）、`name`、`description`、`entry`（包内相对路径，禁止逃逸出包目录）、`interpreter`（可空：`.py` 默认用守护进程的 Python）、`args`（参数声明：name/required/default/label，供 UI 与校验）、`timeout_seconds`、`requires_device`。
- 自动化侧 `action_config`：`{"script_id", "args": [字符串...], "timeout_seconds", "requires_device"}`，保存时对库校验。
- 查看库内容：`GET /api/automations/script-library`；自动化跑脚本用 `POST /api/automations/{id}/run-now`，与定时 tick 走同一条下发路径。

## 执行约定

- 调度器以**独立进程组**异步启动脚本（不阻塞 15 秒 tick），超时杀整组；服务关停时一并清理在途脚本。
- `requires_device=true` 时，调度器代持 Artemis `DeviceExecutionLock`（忙则让路、下个 tick 重试），并注入环境变量 `ARTEMIS_DEVICE_LOCK_HELD=1`、`ARTEMIS_AUTOMATION_ID`、`ARTEMIS_DEVICE_SERIAL`。脚本见到 `ARTEMIS_DEVICE_LOCK_HELD=1` 不应再用自己的忙碌探针自锁（coin-farm 包的 `core.py` 已按此处理，它另有 flock 作脚本间互斥）。
- 结果写回 automations：`script_ok` / `script_failed` / `script_timeout` / `script_error` / `config_error`，失败时保存 stdout 末行或 stderr 尾部摘要。预检后 acquire 的竞态失败单独记 `script_deferred` 并保持 due（不推进周期），下一 tick 重试——抢锁是拥塞，不是脚本错误。
- **到期优先级**：`trigger_config.priority`（默认 0，整数越大越先）让同一 tick 到期的任务排序，时间敏感的短任务（如打卡 20）永远排在填充型长任务（轮转 0）前面。调度器只认这个通用字段，不感知业务。
- **脚本要短**：需要设备超过 ~15 分钟的工作请拆成单段脚本逐段下发（如 `coin-farm/segment`），段间释放设备锁，短任务才能插队；不要在脚本内写小时级循环。背景与教训见 `PROBLEMS.md`。
- **失败兜底（可选）**：script 的 `action_config` 可配 `fallback_goal` + `fallback_on_exit_codes`（默认 `[4,5,7]`）+ `fallback_cooldown_seconds`（默认 1800）。脚本以这些退出码失败后，调度器在锁释放后下发一次该 goal（可用 `{app} {app_label} {kind} {result}` 占位符，由脚本最后一行 JSON 填充），状态记 `fallback_dispatched`；冷却内不重复下发。goal 只做页面恢复/窄动作，业务结果仍以脚本重试为准。

## 原子能力层：android-core

`android-core/` 是与业务无关的通用原子包：设备状态、自检自愈解锁、启动 App、按文字/坐标点击、
方向滑动、UI 节点 dump、截图、回桌面。单发、结构化 JSON、分级退出码，任何业务包与编排都可以
组合它们；业务规则（刷什么、刷多久、收益口径）不要写进原子层。设备号解析顺序：
`--serial` 参数 > `$ARTEMIS_DEVICE_SERIAL` > 唯一在线设备；解锁 PIN 走 `$ARTEMIS_UNLOCK_PIN`。
`android_core.py` 还提供宿主机通用件（参数化解锁、亮度、JSON 原子写/JSONL、
`FileLease` 文件租约）：业务包应直接 import 复用（如 `coin-farm/core.py` 只做
业务适配），**不要再在业务包里复制一份 adb/UI/存储实现**。

## 首个业务包：coin-farm

`coin-farm/` 是金币农场的脚本包（设备自检、状态探针、单段轮转、刷视频、看广告、金币快照、夜间标记），
代码以此处为**权威副本**；`data` 在 `~/data/coin-farm`（脚本内 `COIN_FARM_DATA` 可改向）。
它取代了旧的豆包 CLI 定时与 readtime systemd 定时——旧 `~/readtime` 目录与豆包 skill 已于 2026-12-03 删除，不要再启用或重建。
在 WebUI「自动化」页新建即可接管：建议先建禁用的 script 自动化逐个 run-now 冒烟，再启用定时。

## 加新包

1. 在任一库根目录下新建 `your-pack/`，放脚本与 `artemis-script.json`。
2. 重启 `artemis-ui`（或等库接口下次查询——列表接口实时扫描，无需重启即可见）。
3. WebUI 新建自动化 → 执行方式选「脚本」→ 下拉里选脚本、填参数与超时。
