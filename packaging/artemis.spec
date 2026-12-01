# -*- mode: python ; coding: utf-8 -*-
# artemis.spec — PyInstaller 打包配置（Windows 桌面客户端后端）
# 由 packaging/build-windows.ps1 调用
#
# 产物：dist/artemis-desktop/ (onedir 模式)
# 入口：一个 exe + 子命令分派 (daemon / worker / mcp / run / ui)

import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

block_cipher = None

PROJECT_ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# ---- 数据文件 ----
datas = [
    # 项目根配置
    (os.path.join(PROJECT_ROOT, "config", "artemis.jsonc"), "config"),
    # third_party 代码
    (os.path.join(PROJECT_ROOT, "third_party"), "third_party"),
    # 各 agent 的 prompt (.md/.json)
    (os.path.join(PROJECT_ROOT, "artemis", "agents"), "artemis/agents"),
    # memory / toolchain 的 .md 资源
    (os.path.join(PROJECT_ROOT, "artemis", "memory"), "artemis/memory"),
    # 内置工具链（CI 已填充 adb/scrcpy/helper）
    (os.path.join(PROJECT_ROOT, "resources", "tools"), "resources/tools"),
]

# Angular 构建产物（CI 中先 ng build 再 pyinstaller）
_ui_dist = os.path.join(PROJECT_ROOT, "apps", "showcase_ui", "dist", "frontend", "browser")
if os.path.isdir(_ui_dist):
    datas.append((_ui_dist, "artemis/resources/showcase_ui"))

# ---- 动态导入大户：用 collect_all 一网打尽 ----
hiddenimports = []
for pkg in [
    "langchain", "langchain_core", "langchain_community",
    "langgraph", "langchain_mcp_adapters",
    "google_genai", "langchain_google_genai",
    "langchain_openai", "langchain_anthropic",
    "pydantic", "pydantic_settings",
    "fastapi", "uvicorn", "httpx",
    "cv2", "PIL", "imageio_ffmpeg",
    "uiautomator2", "adbutils",
    "mcp", "mcp.server", "mcp.server.fastmcp",
]:
    try:
        _d, _b, _h = collect_all(pkg)
        datas += _d
        hiddenimports += _h
    except Exception:
        pass

# artemis 自身子模块
hiddenimports += collect_submodules("artemis")
hiddenimports += collect_submodules("mcp_server")
hiddenimports += collect_submodules("apps")

a = Analysis(
    [os.path.join(PROJECT_ROOT, "artemis", "__main__.py")],
    pathex=[PROJECT_ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 构建期不需要的大包，按需裁剪
        "matplotlib.tests",
        "numpy.tests",
        "scipy.tests",
        "IPython",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="artemis-desktop",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,           # 调试期保留控制台；生产可改 False
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="artemis-desktop",
)
