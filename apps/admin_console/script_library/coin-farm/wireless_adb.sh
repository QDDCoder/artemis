#!/usr/bin/env bash
# 无线 ADB _helper：手机与电脑需同一 WiFi。重启手机后若连不上，需 USB 插一次执行：
#   adb -s to7xmvinsouomva6 tcpip 5555
# 然后： ./wireless_adb.sh
set -euo pipefail
HOST="${PHONE_WLAN_IP:-192.168.0.234}"
PORT="${PHONE_ADB_PORT:-5555}"
TARGET="${HOST}:${PORT}"
adb connect "$TARGET"
adb devices -l | rg "$HOST|$PORT|List"
echo "coin-farm 已配置优先 serial: $TARGET"