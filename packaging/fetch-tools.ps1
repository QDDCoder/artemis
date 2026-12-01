# fetch-tools.ps1
# 下载并校验 Windows 版 platform-tools 与 scrcpy，输出到 resources/tools/
# 在 CI (windows-latest) 或本地 Windows 构建机上运行

param(
    [string]$OutDir = "../resources/tools"
)

$ErrorActionPreference = "Stop"

# 版本号
$PlatformToolsUrl = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
$ScrcpyVersion = "v2.7"
$ScrcpyUrl = "https://github.com/Genymobile/scrcpy/releases/download/$ScrcpyVersion/scrcpy-win64-$ScrcpyVersion.zip"

$Tmp = Join-Path $env:TEMP "artemis-fetch-tools"
New-Item -ItemType Directory -Force -Path $Tmp | Out-Null

function Download($url, $dest) {
    Write-Host "Downloading $url ..."
    Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
}

# platform-tools
$ptZip = Join-Path $Tmp "platform-tools.zip"
Download $PlatformToolsUrl $ptZip
Expand-Archive -Path $ptZip -DestinationPath (Join-Path $Tmp "pt") -Force
Copy-Item -Recurse -Force (Join-Path $Tmp "pt/platform-tools") (Join-Path $OutDir "platform-tools")

# scrcpy
$scZip = Join-Path $Tmp "scrcpy.zip"
Download $ScrcpyUrl $scZip
Expand-Archive -Path $scZip -DestinationPath (Join-Path $Tmp "scrcpy") -Force
# scrcpy 解压后是 scrcpy-win64-<version>/ 目录
$scSrc = Get-ChildItem (Join-Path $Tmp "scrcpy") -Directory | Select-Object -First 1
Copy-Item -Recurse -Force $scSrc.FullName (Join-Path $OutDir "scrcpy")

Write-Host "Done. Tools placed under $OutDir"
Write-Host "adb:" (Test-Path (Join-Path $OutDir "platform-tools/adb.exe"))
Write-Host "scrcpy:" (Test-Path (Join-Path $OutDir "scrcpy/scrcpy.exe"))
