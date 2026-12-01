# Artemis Windows 桌面客户端 技术方案

> 状态：方案讨论稿（Phase 0，等待评审）
> 适用：把现有 Artemis（Web + systemd 部署）改造为 Windows 桌面客户端
> 最后更新：2026-12-01

---

## 0. 结论摘要

- **目标**：做一个 Windows 桌面客户端，用户装一次、手机上插/连即可用，无需再装任何三方依赖（Python、adb、scrcpy、ffmpeg 全部内置）。
- **可行**：现有代码架构**本就为打包预留了注入点**（`ToolchainResolver` 的 `ARTEMIS_*_PATH` 环境变量层），MCP 已是完整实现，前端可原样复用。
- **不是重写**：保留 Python 业务引擎（9 万行 LangGraph/Agent/校验/压缩逻辑），只做"外壳 + 打包 + 子进程改造"。
- **主要工作量**：Python 冻结与子进程模型改造、外部二进制打包、首次向导、注册码、CI 打包链。
- **主要风险**：多品牌 ROM 兼容、PyInstaller 隐式依赖、体积、WebView2 缺失。

---

## 1. 背景与目标

### 1.1 现状

| 维度 | 现状 |
|---|---|
| 部署形态 | Ubuntu 服务器跑 daemon，前端 Web 访问，Tailscale 远程接入 |
| 后端 | Python ≥3.12 + LangGraph/LangChain + FastAPI，约 9.2 万行 |
| 前端 | Angular 22（standalone + Signals），约 4 万行 TS |
| 设备接入 | ADB（有线/无线），scrcpy 录屏，无障碍 Helper APK |
| 模型 | OpenAI 兼容端点（自部署 Qwen / 云端 API） |
| MCP | 已实现（FastMCP，stdio + SSE） |
| 客户端 SDK | `packages/artemis-client`（零依赖 Python，面向远程接入） |

### 1.2 目标

- **平台**：仅 Windows。
- **形态**：完整本地客户端——设备直连用户本机，引擎与全部依赖内置。
- **依赖**：终端用户**零额外安装**（WebView2 除外，见风险）。
- **分发**：定向内部分发，一机一码。
- **远程**：彻底去掉 Tailscale（不稳定），不再依赖任何内网穿透。

### 1.3 非目标

- 不做 macOS / Linux 客户端（本轮）。
- 不在本轮重写 Python 业务逻辑。
- 不做公开应用商店分发。

---

## 2. 已确认决策

| # | 维度 | 决策 | 备注 |
|---|---|---|---|
| D1 | 平台 | 仅 Windows | 省 macOS 公证与跨平台矩阵 |
| D2 | 形态 | 完整本地客户端 | 设备接本机 |
| D3 | 技术栈 | Tauri（Rust 壳）+ 复用 Angular + 冻结 Python sidecar | 不重写业务逻辑 |
| D4 | 打包 | GitHub Actions `windows-latest` 云构建 | 不常备 Windows 机 |
| D5 | 远程 | 彻底去掉 Tailscale | 砍掉 SSH/反代/token 设计 |
| D6 | 连接 | 有线 USB + 无线 ADB 并重 | 需处理驱动与 ROM 差异 |
| D7 | 分发 | 定向内部分发 | 签名/杀软压力下调 |
| D8 | 模型 | 用户自备 API Key | 内置常见厂商预设 |
| D9 | 用户 | 小白 + 技术用户兼顾 | 向导 + 高级选项 |
| D10 | 授权 | 一机一码，离线签名式 | 由发放方签发 |
| D11 | MCP | 开放（复用现有实现） | stdio + SSE |
| D12 | 代码库 | 复制为独立仓库 `artemis-desktop` | 不动线上 `artemis` |

---

## 3. 目标架构

### 3.1 分层

```
┌─────────────────────────────────────────────────────────────┐
│  Tauri 桌面应用（Rust 壳 + WebView2）                          │
│  ├─ 窗口 / 托盘 / 单实例锁 / 开机自启 / 自动更新              │
│  ├─ 授权层：机器码生成 + 注册码验签（Ed25519）                │
│  ├─ 进程管理：拉起/守护/回收 Python sidecar 与子进程          │
│  └─ WebView：加载现有 Angular 构建产物（原样复用）            │
│        │  HTTP 127.0.0.1:<动态端口>                           │
│        ▼                                                      │
│  Python sidecar（PyInstaller onedir 冻结）                    │
│  ├─ artemis-desktop.exe  daemon   → FastAPI + 任务队列        │
│  ├─ artemis-desktop.exe  worker   → 任务执行子进程            │
│  └─ artemis-desktop.exe  mcp      → MCP server（stdio/SSE）   │
│        │                                                      │
│        ├─ 设备控制：adb / uiautomator2 / 无障碍 Helper        │
│        └─ 录屏与视频：scrcpy / ffmpeg                         │
│                                                               │
│  resources/                                                   │
│  ├─ tools/platform-tools/  (adb.exe + dll)                    │
│  ├─ tools/scrcpy/          (scrcpy.exe + scrcpy-server + dll) │
│  └─ tools/helper/          (Accessibility Helper APK)         │
└─────────────────────────────────────────────────────────────┘
        │ USB / 无线(局域网)
        ▼
   Android 设备
```

### 3.2 进程模型

```
Tauri 主进程
  └─ spawn: artemis-desktop.exe daemon        （1 个，常驻）
        └─ spawn: artemis-desktop.exe worker  （N 个，按任务）
        └─ spawn: adb.exe / scrcpy.exe        （外部工具）
  └─ spawn: artemis-desktop.exe mcp           （可选，按需）
```

- **单入口再分派**：冻结后没有独立 Python 解释器，所有子进程改为调用**同一个 exe** 携带子命令（`daemon` / `worker` / `mcp`），入口按 `sys.argv` 分派。
- 需要 `multiprocessing.freeze_support()`；uvicorn `--reload` 在冻结环境不可用。
- 所有子进程创建统一加 `CREATE_NO_WINDOW`，避免黑框闪烁。

### 3.3 目录与数据位置

| 内容 | 位置 |
|---|---|
| 程序与内置资源 | 安装目录（只读） |
| 配置（`.env`/`artemis.jsonc`） | `%APPDATA%\Artemis\config\` |
| 数据（traces/images/videos/db） | `%LOCALAPPDATA%\Artemis\data\` |
| 日志 | `%LOCALAPPDATA%\Artemis\logs\` |
| 注册码 | `%APPDATA%\Artemis\license.dat`（加密） |

> 现有 [paths.py](../../artemis/config/paths.py) 默认把 traces 放在程序根目录，需改为按 `ARTEMIS_APP_DIR` 指向上述位置。

---

## 4. 关键技术方案

### 4.1 Python 冻结与子进程改造

- **工具**：PyInstaller `onedir` 模式（不要 onefile：体积解压慢、杀软误报高）。
- **入口改造**：新增统一入口 `artemis_desktop.py`，按 `argv[1]` 分派到 daemon / worker / mcp。
- **隐式依赖**：langchain/langgraph/google-genai 等动态导入需在 `.spec` 显式 `hiddenimports`；`datas` 必须覆盖：
  - `artemis/**/*.md`、`*.json`（各 agent 的 prompt/配置）
  - `config/artemis.jsonc`、`third_party/`
  - `apps/showcase_ui/dist/**`（Angular 构建产物）
  - `tools/`、`resources/`
- **验收**：冻结产物能在干净 Windows 上冷启动、连设备、跑通一个 Flash 任务。

### 4.2 外部工具链注入

现有 [resolver.py](../../artemis/toolchain/resolver.py) 的 Tier 1 直接支持环境变量覆盖，**无需改解析逻辑**：

| 工具 | 注入环境变量 | 资源位置 |
|---|---|---|
| adb | `ARTEMIS_ADB_PATH` | `resources/tools/platform-tools/adb.exe` |
| scrcpy | `ARTEMIS_SCRCPY_PATH` | `resources/tools/scrcpy/scrcpy.exe` |
| ffmpeg | 走 pip 的 imageio-ffmpeg（已内置） | 随依赖打包 |
| Helper APK | 运行时推送 | `resources/tools/helper/*.apk` |

- Tier 5 已有"Python 库内置二进制回退"，ffmpeg 天然命中，无需单独处理。
- scrcpy 需保证 `scrcpy-server` 与主程序同目录（scrcpy 运行要求）。
- uiautomator2 的设备端 agent 需**预置进资源**，避免联网从 GitHub 下载。

### 4.3 前端复用

- 直接加载 `apps/showcase_ui/dist/frontend/browser` 到 Tauri WebView，**零重写**。
- 需要调整的仅是"如何拿到后端地址"：由 Tauri 注入动态端口（替代当前写死的 `:8000`）。
- 现有自研 i18n（中/英）保留；桌面端新增文案（向导、授权）在各 `locales/{zh,en}/` 加文件。

### 4.4 MCP 接口开放

- 复用 [mcp_server](../../mcp_server)：统一入口增加 `mcp` 子命令，`--transport stdio|sse`。
- **stdio**：供 Claude Desktop / Cursor 等 IDE 接入（由 IDE 拉起 exe）。
- **SSE**：供局域网内其他客户端接入（默认只绑 `127.0.0.1`）。
- UI 增加：MCP 开关、一键"复制 MCP 配置"（写入各 IDE 配置）、当前 MCP 状态展示。

### 4.5 注册码（一机一码）

**方案：离线签名（Ed25519）**

```
机器码 = hash( CPU ID + 主板序列号 + 系统盘序列号 )   # 生成稳定、换网卡不失效
注册码 = sign_private( 机器码 + 有效期 + 功能位 )      # 你用私钥签发
客户端 = verify_public( 注册码, payload )              # 内置公钥校验
```

- **发放流程**：客户端展示机器码 → 用户发给你 → 签名工具生成注册码 → 用户填入 → 校验放行。
- **实现位置**：Rust 侧（抗绕过），启动即校验；失败进入激活界面并限制功能。
- **防护点**：时钟回拨检测、注册码本地加密、可加试用/宽限期。
- **强度诚实说明**：防误用足够；**不防逆向破解**。强防护需联网校验 + 加壳，本场景不划算。

### 4.6 依赖瘦身

Windows-only + OpenAI 兼容端点场景下可裁剪，目标把安装包从 1–1.5GB 降到约 0.6–0.9GB：

| 依赖 | 处理 | 前置确认 |
|---|---|---|
| `opencv-python` | 换 `opencv-python-headless` | 是否用到 GUI 窗口 |
| `google-genai` / `langchain-google-genai` / `langchain-google-vertexai` / `langchain-anthropic` | 若仅用 OpenAI 端点则移除 | 代码内是否有硬导入 |
| `matplotlib` | 仅调试可视化则改可选 | 视频时间线是否依赖 |
| `jupyter-client` / `ipykernel` | 仅 python_executor 需要，改可选 | 该工具是否保留 |

> 裁剪前必须逐项验证代码无硬依赖，否则运行时崩溃。

### 4.7 设备连接（有线 / 无线并重）

| 方式 | 用户操作 | 已知坑 |
|---|---|---|
| USB 有线 | 插线 → 手机确认"允许调试" | 部分品牌需厂商驱动；小米需开"USB 调试(安全设置)" |
| 无线 | 同局域网 → 首次 `adb tcpip` / Android 11+ `adb pair` 配对码 | 不同 ROM 配对流程不同 |

- **adb 端口冲突**：用户装了模拟器（MuMu/雷电/夜神）会抢占 5037，需探测并提示。
- **驱动引导**：USB 路径下提供驱动安装指引（部分需管理员）。
- **一键配对向导**：把配对流程做成 GUI 步骤，降低小白门槛。

### 4.8 首次启动向导

1. 激活（输入注册码）
2. 配置 LLM：内置常见厂商预设（DeepSeek / 通义 / Kimi 等），用户只需粘贴 Key；高级页可改 base_url/model/thinking
3. 连接设备（USB / 无线配对）
4. 安装 Helper APK + 授权

---

## 5. 打包与构建（GitHub Actions）

```
push tag → windows-latest runner
  ├─ setup Python 3.12 + Node 22 + Rust + Tauri CLI
  ├─ npm ci && ng build            （构建 Angular）
  ├─ pyinstaller artemis.spec      （冻结后端，onedir）
  ├─ 下载 Windows 版 platform-tools / scrcpy 放入 resources
  ├─ tauri build                   （出 .exe / .msi）
  └─ 上传产物到 Release / 制品库
```

- **缓存**：pip / npm / cargo 缓存，缩短构建时间。
- **签名**：定向分发可先用自签名或不签名 + 说明文档。
- **产物**：`Artemis-Setup-x.y.z.exe`（NSIS）+ `Artemis-x.y.z.msi`。
- **注意**：Tauri 与 PyInstaller 均不能跨平台编译，所以整条链必须在 Windows 上。

---

## 6. 里程碑规划

| 阶段 | 目标 | 交付 |
|---|---|---|
| **M0 可行性 PoC** | 冻结后端能跑 + Tauri 能拉起 + adb 注入生效 | 一份能连手机跑通任务的本地程序 |
| **M1 最小客户端** | Tauri 壳 + sidecar + 现有 Angular UI 打通 | 本地可用的桌面客户端（开发态） |
| **M2 打包分发** | GitHub Actions 出安装包 | 内部可安装可用的 exe/msi |
| **M3 产品化** | 注册码 + 首次向导 + MCP 开关 + 日志上报 | 可交付给用户体验 |
| **M4 打磨** | 依赖瘦身 + ROM 兼容 + 体积优化 + 更新 | 稳定版 |

> M0 是关键门禁：如果冻结 + 注入在 PoC 阶段就卡住，整个方案需要重新评估。

---

## 7. 风险与对策清单

| # | 风险 | 影响 | 对策 |
|---|---|---|---|
| R1 | PyInstaller 隐式依赖缺失 | 运行时崩溃 | 用 `--collect-all` + 手工 spec + 冷启动冒烟测试 |
| R2 | 子进程模型改造遗漏 | worker 起不来 | 统一入口再分派 + freeze_support，全量回归 spawn 点 |
| R3 | 多品牌 ROM 兼容 | 用户连不上 | 兼容性测试矩阵 + 引导文案 + 一键诊断 |
| R4 | Windows USB 驱动 | 有线连不上 | 驱动引导 + 主推无线兜底 |
| R5 | adb 5037 端口冲突 | 连不上 | 启动探测 + 冲突提示 |
| R6 | WebView2 缺失（老 Win10） | 装完白屏 | 安装包内置引导安装器 / 固定版本运行时 |
| R7 | 杀软误报 | 用户装不上 | onedir + 加白名单说明（定向分发可接受） |
| R8 | 安装包体积大 | 下载/安装慢 | 依赖裁剪 + onedir 压缩 |
| R9 | 中文/空格/长路径 | 启动失败 | 统一用 `%APPDATA%`；验证中文用户名；启用长路径 |
| R10 | 进程残留 | 占端口/占设备 | Tauri 生命周期绑定 + 退出时回收子进程；不误杀 adb server |
| R11 | 无崩溃可观测 | 无法排障 | 本地日志 + 可选上报 + 一键导出诊断包 |
| R12 | API Key 明文泄露 | 安全问题 | 本地加密存储 |
| R13 | 注册码被破解 | 授权失效 | 接受（定向分发），必要时再加联网校验 |
| R14 | FFmpeg 许可证 | 合规风险 | 发布前复核 imageio-ffmpeg 内置二进制的许可（是否含 GPL 组件） |
| R15 | 时钟回拨绕过有效期 | 授权失效 | 启动校验时间单调性 |

---

## 8. 待定问题

1. **代码库落地位置**：确认新建 `artemis-desktop` 独立仓库（建议）还是长期分支。
2. **依赖裁剪范围**：逐项确认 4.6 中依赖是否可去。
3. **登录/账号**：定向分发是否需要任何用户体系（当前倾向不需要，纯注册码）。
4. **更新机制**：简单覆盖更新 vs Tauri updater（含签名与更新服务器）。
5. **MCP 暴露范围**：仅 stdio，还是同时开 SSE 给局域网。
6. **FFmpeg 许可**：正式发布前必须查清并留档。

---

## 附录 A：与现有资产的复用关系

| 现有资产 | 桌面客户端中的角色 |
|---|---|
| `artemis/`（引擎） | 原样复用，仅改数据目录与子进程入口 |
| `apps/admin_console/`（FastAPI） | 作为 sidecar 的 daemon |
| `apps/showcase_ui/`（Angular） | 原样塞进 WebView |
| `mcp_server/` | 加 `mcp` 子命令后复用 |
| `packages/artemis-client/` | 本轮不直接用（远程 SDK 场景），可保留 |
| `packages/artemis-accessibility-helper/` | APK 作资源打包 |
| `artemis/toolchain/resolver.py` | 复用其 `ARTEMIS_*_PATH` 注入层 |
| `scripts/start.sh` `.ps1` | 逻辑参考，重写为 Tauri 启动流程 |
