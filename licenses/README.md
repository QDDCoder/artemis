# 第三方许可证清单

本目录收录桌面客户端打包时随附的所有第三方组件许可证。正式对外分发前必须完整核对。

## 待核对清单

| 组件 | 来源 | 许可证 | 状态 |
|---|---|---|---|
| artemis 本体 | google/artemis | Apache-2.0 | ✅ 本项目 |
| Android platform-tools (adb) | Google | Apache-2.0 | 待确认 |
| scrcpy + scrcpy-server | Genymobile | Apache-2.0 | 待确认 |
| ffmpeg (imageio-ffmpeg 内置) | imageio | **待复核**（可能含 GPL 组件如 libx264） | ⚠️ 必须复核 |
| PyInstaller | PyInstaller | GPL-2.0 + 例外 | 需确认打包产物分发合规 |
| Tauri | Tauri | MIT / Apache-2.0 | 待确认 |
| Angular | Google | MIT | 待确认 |

## 关键风险

- **ffmpeg**：imageio-ffmpeg 内置的二进制是否包含 GPL 组件（libx264 等）直接影响分发义务。发布前必须运行 `ffmpeg -version` 并根据配置确认。
- **PyInstaller**：打包产物的分发需遵守其 bootloader 的 GPL 例外条款。

> 本文件为骨架，正式分发前由 `packaging/` 脚本自动生成完整清单。
