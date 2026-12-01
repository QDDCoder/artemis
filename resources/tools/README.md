# 内置工具链资源

桌面客户端打包时会将以下外部二进制放置在此目录，运行时通过环境变量注入给 Python 后端。

## 目录结构（Windows 打包后）

```
resources/tools/
├── platform-tools/
│   ├── adb.exe
│   ├── AdbWinApi.dll
│   ├── AdbWinUsbApi.dll
│   └── ...                (Android SDK platform-tools)
├── scrcpy/
│   ├── scrcpy.exe
│   ├── scrcpy-server
│   ├── SDL2.dll
│   ├── libavcodec-*.dll
│   └── ...                (scrcpy 运行依赖)
└── helper/
    └── ArtemisAccessibilityHelper.apk
```

## 注入方式

Python 后端的 [ToolchainResolver](../../artemis/toolchain/resolver.py) 优先读取以下环境变量（Tier 1），桌面壳在启动 sidecar 时设置：

| 工具 | 环境变量 | 值 |
|---|---|---|
| adb | `ARTEMIS_ADB_PATH` | `<app>/resources/tools/platform-tools/adb.exe` |
| scrcpy | `ARTEMIS_SCRCPY_PATH` | `<app>/resources/tools/scrcpy/scrcpy.exe` |
| ffmpeg | （无需） | 随 pip 包 imageio-ffmpeg 内置 |
| Helper APK | （运行时推送） | `<app>/resources/tools/helper/*.apk` |

## 注意

- 本目录在源码仓库中只保留 README，二进制由 CI 构建时下载填充（见 `packaging/fetch-tools.ps1`）。
- scrcpy 的 `scrcpy-server` 必须与主程序同目录。
- uiautomator2 的设备端 agent 需预置进 `helper/`，避免首次连接联网下载。
