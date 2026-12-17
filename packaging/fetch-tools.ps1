# fetch-tools.ps1
# 下载并校验 Windows 版 platform-tools 与 scrcpy，输出到 resources/tools/
# 在 CI (windows-latest) 或本地 Windows 构建机上运行

param(
    [string]$OutDir = (Join-Path $PSScriptRoot "..\resources\tools")
)

$ErrorActionPreference = "Stop"
$OutDir = [System.IO.Path]::GetFullPath($OutDir, $PSScriptRoot)
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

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
$ptOut = Join-Path $OutDir "platform-tools"
New-Item -ItemType Directory -Force -Path $ptOut | Out-Null
Copy-Item -Recurse -Force (Join-Path $Tmp "pt/platform-tools/*") $ptOut

# scrcpy
$scZip = Join-Path $Tmp "scrcpy.zip"
Download $ScrcpyUrl $scZip
Expand-Archive -Path $scZip -DestinationPath (Join-Path $Tmp "scrcpy") -Force
# scrcpy 解压后是 scrcpy-win64-<version>/ 目录
$scSrc = Get-ChildItem (Join-Path $Tmp "scrcpy") -Directory | Select-Object -First 1
$scOut = Join-Path $OutDir "scrcpy"
New-Item -ItemType Directory -Force -Path $scOut | Out-Null
Copy-Item -Recurse -Force (Join-Path $scSrc.FullName "*") $scOut

Write-Host "Done. Tools placed under $OutDir"
if (-not (Test-Path (Join-Path $OutDir "platform-tools/adb.exe"))) { throw "adb.exe was not found after extraction" }
if (-not (Test-Path (Join-Path $OutDir "scrcpy/scrcpy.exe"))) { throw "scrcpy.exe was not found after extraction" }
Write-Host "adb and scrcpy were verified."
