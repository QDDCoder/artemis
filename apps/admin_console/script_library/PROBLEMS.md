# Artemis 自动化实测问题与通用解法

记录 coin-farm 落地过程中在 Artemis 编排层暴露的问题。原则：能在编排层/
原子层一次解决的，不在单个业务包里打补丁；业务包只留业务规则。
状态以 2026-12-03 处理后为准。

**2026-12-10 v2**：coin-farm 白天改为 `daytime-tick`（3:2:1 + vLLM 巡检 + flash 脉冲）；
已删除 `farm_segment` / `ads-one` / `earn-stream-one` / `task-center-session`。
下文凡写 `coin-farm/segment`、`farm_segment` 处，均指 **旧方案**，现行见 `coin-farm/SCHEDULE.md`。

## 已处理（通用机制）

### P1 长任务独占设备，短任务被饿死
- 证据：旧 `farm_round` 一轮 180 分钟连续持锁；`CF·金币快照对账` 01:35
  触发后报 `Device already controlled by an earlier queued task`，
  `CF·任务中心清扫` 只停在 `dispatched` 无完成回写。
- 根因：编排粒度太粗——调度器之下还有一层 3 小时内部循环，调度器无从插队。
- 通用解法：**单段化**。业务包只提供单发/单段脚本（≤~15 分钟），由
  Artemis 逐段下发（`coin-farm/segment`，一段 = 1 批广告或刷 1 个 App），
  段间释放设备锁。180 分钟的 `farm_round` 与重复决策的 `next_task` 已删除。

### P2 抢锁失败被记成脚本错误，还跳过一整个周期
- 证据：快照任务的 `script_error: Device '…' is already controlled…`。
- 根因：忙碌预检与真正 acquire 之间有竞态，异常统一落 `script_error`，
  且 `record_run` 把 next_run_at 推进到下个周期。
- 通用解法：调度器单独捕获 `DeviceBusyError` → `script_deferred`，
  保留原 next_run_at 保持 due，下一 tick（15s）重试。见
  `automation_scheduler.AutomationScheduler._run_script`。

### P3 到期任务无优先级
- 证据：多个自动化同一 tick 到期时按 DB 返回顺序先到先得，值守类
  （打卡）与填充类（刷视频）同级竞争。
- 通用解法：`trigger_config.priority`（默认 0，整数，越大越先）。tick 内
  按 `(-priority, next_run_at)` 排序。当前约定：打卡 20、夜间签到 15、
  快照/任务中心 10、分段轮转 0。调度器不感知具体业务。

### P4 两层编排、两套决策
- 证据：`farm_round` 内部轮转（5 App）、`next_task` 排班（brush_rotate
  只有 3 App）、独立 automations（广告批次/补量）三套逻辑并存且不一致；
  `next_task` 还引用已删除的豆包 prompts 文件。
- 通用解法：**编排只在 Artemis**（触发、优先级、重试），决策只在业务段
  脚本（`farm_segment` 按 `config.segment.cycle` + `state.seg_seq` 推进，
  失败不推进、下 tick 原段重试）。

### P5 通用能力被业务包复制
- 证据：`coin-farm/core.py` 曾整份复制 adb/自愈/解锁/UI 解析/截图/状态
  存储，与 `android-core` 两处实现逐渐漂移（如解锁 PIN 输入方式不同）。
- 通用解法：原子层补齐通用件——参数化解锁 `unlock_with`、亮度
  `brightness`、XML 内查找 `find_in_xml`、JSON 原子写/JSONL/`FileLease`
  文件租约（见 `android_core.py` 的 host-side plumbing 段）；
  `coin-farm/core.py` 改为薄适配（业务配置、设备候选、state/lease 语义）。

### P6 截图无界增长
- 证据：旧数据目录截图涨到 ~359M（ads/shots PNG 为主），被迫整目录清理。
- 通用解法：数据留存策略归业务数据层：`core.prune_screenshots()`
  按 `config.data.screenshot_retention_days`（默认 7 天）删过期 PNG，
  `farm_segment` 每天首次运行自动执行一次。

### P7 中断恢复不干净
- 证据：人工 SIGINT 停长轮后 automation 记 `script_failed` 并带堆栈，
  手机亮度停在 8（finally 的恢复未覆盖被杀段的子进程场景）。
- 通用解法：同 P1 单段化——最坏只损失一段（≤15 分钟）；每段开始压亮度、
  `finally` 恢复原值（`farm_segment` + `android_core.brightness`）。
  残留：调度器 stop/restart 时在途脚本的子进程组清理仍靠进程组信号，
  被 SIGKILL 的段亮度要靠下一段开始时重新捕获，属可接受范围。

### P8 失败无分级：要么无限重试，要么直接失败
- 证据：复盘 8,528 条历史 run 记录，8,407 条是 5 分钟内刷屏的 `busy`
  （拥塞被当失败反复下发，还把真实失败率统计污染到不可用）；真实
  页面类失败（广告 `not_ad`、头条 `entry_unknown`）则没有任何升级
  通道，只能等下一轮碰运气；单段化初版还有“失败原地每分钟重试、
  一段堵死整个轮转”的隐患。
- 通用解法（失败分级，调度层与业务层各管一半）：
  1. **瞬态**（busy / no_device / locked）：不是失败。调度器记
     `script_deferred` 延后；脚本 busy 改为只输出不写 run 日志。
  2. **页面类硬失败**（退出码 4/5/7）：调度器通用兜底——automation 可
     配 `fallback_goal`（可用 `{app_label}` 等占位符，由脚本最后一行
     JSON 填充）、`fallback_on_exit_codes`、`fallback_cooldown_seconds`
     （默认 1800s 防刷屏）。脚本失败后锁已释放，调度器下发一条窄
     goal 恢复页面，状态记 `fallback_dispatched`；任务保持 due，
     goal 结束后脚本自然重试。已用模拟硬失败脚本端到端验证。
  3. **熔断**（业务层）：`farm_segment` 按日计数同段页面类失败，
     累计 3 次直接跳段推进轮转，不让一段堵死全天。
  4. **证据**：每次页面类失败往 `logs/failures.jsonl` 落一条
     （seq/kind/app/退出码/结果/fail_count/focus/截图路径，
     截图存 `logs/failures/`），广告失败日志补回 focus 字段——
     下次复盘先看这份文件，不再从 8 千行噪声里捞针。
  5. **红线类**（验证码/账号异常）：不自动介入，停手报人（见 BUSINESS）。

## 业务层保留的实测结论（非编排问题，不上升为机制）

### P9 agent 自报数字不可信
flash 曾把金币档位领错报数、把快手认成抖音。约定保持：goal 只装一条
动作链（≤8 步）、开头写明 App 名、金额一律以脚本快照/截图对账
（见 `coin-farm/BUSINESS.md` 的 goal 模板与红线）。

### P10 息屏刷视频不计观看时长
2026-12-02 对照实测：抖音息屏段动作都执行但时长记账 0。故刷视频保持
最低亮度亮屏（亮度 8），不指望息屏省电薅时长。细节见 BUSINESS.md。

### P11 广告/任务入口脆弱
证据：`CF·广告大批量` 40 条一批 00:20 全灭（`not_ad×3`）、头条
`entry_unknown`、抖音 `entry_ok=false` 却 `ok`。约定保持：脚本用分级
退出码（5 入口未找到 / 7 卡住）明确失败、编排层才允许下发一次 goal
兜底找入口；40 条大批量已禁用，改由分段轮转按日配额小批推进
（`ads_watched_today >= daily_quota` 自动跳过广告段）。

## 未完全解决（明确留痕）

- **文档与 DB 漂移**：BUSINESS.md 曾写间隔 185 分钟/禁用清单，与 DB
  实际（60 分钟/多项启用）不一致。本次已按 DB 对齐 BUSINESS.md；
  长期解法是自动化清单以 DB 为唯一事实源，文档只写规则不写开关状态
  ——本文与 BUSINESS.md 若再与 DB 不符，以 DB 为准并回改文档。
- **解锁 PIN 明文**：`coin-farm/config.json` 仍有 PIN 兜底值。
  `core.pin()` 已优先读 `PHONE_UNLOCK_PIN` / `ARTEMIS_UNLOCK_PIN`
  环境变量；彻底去除明文需先给 artemis-ui 服务注入该环境变量并验证
  锁屏解锁一次，再删 config 值。本次未动，避免锁死设备。
- **夜间签到 goal ×5 仍禁用待冒烟**：已设 priority=15，启用后可段间
  插队执行；首次启用当晚需人工看一轮 traces 再转常开。
