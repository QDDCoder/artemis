# build-windows.ps1
# Windows 桌面客户端完整构建流程
# 在 CI (windows-latest) 或本地 Windows 构建机上运行
#
# 步骤：1. 构建 Angular → 2. 拉取工具链 → 3. PyInstaller 冻结 → 4. Tauri 打包

param(
    [string]$Version = "0.1.0",
    [switch]$SkipTauri   # 只构建后端，不打 Tauri 包（调试用）
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

Write-Host "=== Artemis Desktop Build v$Version ===" -ForegroundColor Cyan

# 0. 环境检查
Write-Host "[0/5] 检查环境..."
python --version
node --version
cargo --version 2>$null
if (-not (Get-Command tauri -ErrorAction SilentlyContinue)) {
    Write-Host "安装 Tauri CLI..."
    cargo install tauri-cli --version "^2"
}

# 1. 构建 Angular 前端
Write-Host "[1/5] 构建 Angular 前端..."
Push-Location apps/showcase_ui
npm ci
npm run build
Pop-Location
$UiDist = "apps/showcase_ui/dist/frontend/browser"
if (-not (Test-Path $UiDist)) { throw "Angular 构建失败：$UiDist 不存在" }

# 2. 拉取内置工具链
Write-Host "[2/5] 拉取 adb/scrcpy..."
& "$PSScriptRoot/fetch-tools.ps1"

# 3. PyInstaller 冻结后端
Write-Host "[3/5] PyInstaller 冻结后端..."
pip install pyinstaller
pyinstaller --noconfirm --clean "$PSScriptRoot/artemis.spec"
$BackendDir = "dist/artemis-desktop"
if (-not (Test-Path "$BackendDir/artemis-desktop.exe")) { throw "PyInstaller 失败" }

# 4. 验证后端能启动
Write-Host "[4/5] 后端冒烟测试..."
$env:ARTEMIS_ADB_PATH = (Resolve-Path "resources/tools/platform-tools/adb.exe").Path
$env:ARTEMIS_SCRCPY_PATH = (Resolve-Path "resources/tools/scrcpy/scrcpy.exe").Path
$p = Start-Process -FilePath "$BackendDir/artemis-desktop.exe" -ArgumentList "ui","--host","127.0.0.1","--port","18000","--no-open" -PassThru -NoNewWindow
Start-Sleep -Seconds 8
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:18000/api/health" -UseBasicParsing -TimeoutSec 5
    if ($r.StatusCode -ne 200) { throw "健康检查返回 $($r.StatusCode)" }
    Write-Host "  后端健康检查通过" -ForegroundColor Green
} finally {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
}

if ($SkipTauri) {
    Write-Host "已跳过 Tauri 打包，后端产物在 dist/artemis-desktop/" -ForegroundColor Yellow
    exit 0
}

# 5. Tauri 打包
Write-Host "[5/5] Tauri 打包..."
Push-Location apps/desktop
npm ci
npm run tauri build -- --version $Version
Pop-Location

Write-Host "=== 构建完成 ===" -ForegroundColor Green
Write-Host "产物：apps/desktop/src-tauri/target/release/bundle/"
