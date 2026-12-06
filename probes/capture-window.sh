#!/bin/bash
# Снимок окна Ученика. Старые запросы системы закрываем до запуска.
# Новый запрос локальной сети или чёрный кадр роняют шаг.
set -euo pipefail
APP=$(find src-tauri/target -path '*/bundle/macos/*.app' -type d 2>/dev/null | awk 'NR==1 { print; exit }') || true
if [ -z "${APP}" ]; then
  echo "no app bundle"
  exit 1
fi
echo "app ${APP}"

# macOS показывает запрос локальной сети окном UserNotificationCenter.
# Файрвол и это окно гасим до запуска и всё время снимков.
sudo /usr/libexec/ApplicationFirewall/socketfilterfw --setglobalstate off || true
killall UserNotificationCenter || true
(
  while true; do
    killall UserNotificationCenter >/dev/null 2>&1 || true
    sleep 2
  done
) &
UNC_KILL_PID=$!
trap 'kill "$UNC_KILL_PID" >/dev/null 2>&1 || true' EXIT

osascript <<'APPLESCRIPT' || true
tell application "System Events"
  if exists process "UserNotificationCenter" then
    tell process "UserNotificationCenter"
      repeat with w in windows
        try
          click button "Don't Allow" of w
        end try
      end repeat
    end tell
  end if
end tell
APPLESCRIPT
sleep 1

xattr -cr "${APP}" || true
codesign --force --sign - "${APP}" || true
open "${APP}"

cat > /tmp/list-windows.swift <<'SWIFT'
import Foundation
import CoreGraphics

func number(_ value: Any?) -> Int {
  if let value = value as? Int { return value }
  if let value = value as? Double { return Int(value) }
  if let value = value as? CGFloat { return Int(value) }
  return 0
}

let info = CGWindowListCopyWindowInfo([.optionAll], kCGNullWindowID) as? [[String: Any]] ?? []
for item in info {
  let owner = item[kCGWindowOwnerName as String] as? String ?? ""
  let name = item[kCGWindowName as String] as? String ?? ""
  let id = number(item[kCGWindowNumber as String])
  let bounds = item[kCGWindowBounds as String] as? [String: Any] ?? [:]
  let x = number(bounds["X"])
  let y = number(bounds["Y"])
  let w = number(bounds["Width"])
  let h = number(bounds["Height"])
  print("\(id)\t\(x),\(y),\(w)x\(h)\t\(owner)\t\(name)")
}
SWIFT
swiftc -O -o /tmp/list-windows /tmp/list-windows.swift

found=0
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25; do
  sleep 1
  killall UserNotificationCenter >/dev/null 2>&1 || true
  /tmp/list-windows > window-list.txt 2>/tmp/list-windows.err || true
  if awk -F '\t' '$3=="Ученик" && $2 ~ /x/ {split($2,a,","); split(a[3],b,"x"); if ((b[1]+0)>400 && (b[2]+0)>300) ok=1} END{exit !ok}' window-list.txt; then
    found=1
    break
  fi
done
echo "---- windows ----"
cat window-list.txt || true
if awk -F '\t' 'BEGIN{bad=0} tolower($3)=="python" || index(tolower($0), "local network") || index(tolower($0), "allow \"python\"") || index($0, "найти устройства") || $3=="UserNotificationCenter" {bad=1} END{exit !bad}' window-list.txt; then
  echo "LOCAL_NETWORK_PROMPT"
  exit 2
fi
if [ "${found}" != "1" ]; then
  echo "APP_WINDOW_MISSING"
  exit 3
fi

echo "home window listed"
screencapture -x app-window.png

python3 - <<'PY'
import pathlib, struct, sys
path = pathlib.Path("app-window.png")
data = path.read_bytes()
if data[:8] != b"\x89PNG\r\n\x1a\n":
    print("not a png")
    sys.exit(4)
width, height = struct.unpack(">II", data[16:24])
print(f"home png {len(data)} {width}x{height}")
# Пустой слой окна был около 7 КиБ. Живой экран — от десятков КиБ.
if len(data) < 20000 or width < 800 or height < 500:
    print("BLACK_SCREEN")
    sys.exit(5)
PY

BIN="${APP}/Contents/MacOS/uchenik"
if [ ! -x "${BIN}" ]; then
  BIN=$(find "${APP}/Contents/MacOS" -type f -perm -111 | awk 'NR==1 { print; exit }') || true
fi

shot_page() {
  local page="$1"
  local file="$2"
  osascript -e 'tell application "Ученик" to quit' >/dev/null 2>&1 || true
  pkill -f uchenik-core || true
  sleep 1
  echo "${page} via ${BIN}"
  UCHENIK_START_PAGE="${page}" "${BIN}" >/tmp/uchenik-"${page}".log 2>&1 &
  sleep 8
  killall UserNotificationCenter >/dev/null 2>&1 || true
  /tmp/list-windows > window-list.txt 2>/tmp/list-windows.err || true
  if [ "$page" = "learning" ] || [ "$page" = "shtirlits" ]; then
    python3 probes/check-catalog.py
  fi
  if awk -F '\t' 'BEGIN{bad=0} tolower($3)=="python" || index(tolower($0), "local network") || index(tolower($0), "allow \"python\"") || index($0, "найти устройства") || $3=="UserNotificationCenter" {bad=1} END{exit !bad}' window-list.txt; then
    echo "LOCAL_NETWORK_PROMPT"
    exit 2
  fi
  screencapture -x "${file}"
  SHOT_FILE="${file}" python3 - <<'PY'
import os, pathlib, sys
path = pathlib.Path(os.environ["SHOT_FILE"])
data = path.read_bytes()
print(f"{path.name} {len(data)}")
if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 20000:
    print("SCREEN_TOO_SMALL")
    sys.exit(6)
PY
}

shot_page learning app-learning.png
shot_page chat app-chat.png
shot_page knowledge app-knowledge.png
shot_page notes app-notes.png
shot_page skills app-skills.png
shot_page development app-development.png
shot_page connect app-connect.png
shot_page telegram app-telegram.png
shot_page settings app-settings.png
shot_page activity app-activity.png
shot_page ready app-home-ready.png
shot_page float app-float.png
shot_page wizard app-wizard.png
shot_page home-dark app-home-dark.png
shot_page home-1024 app-home-1024.png
shot_page shtirlits app-shtirlits.png
python3 probes/check-actions.py
CORE=$(find "${APP}" -type f -name 'uchenik-core*' | awk 'NR==1 { print; exit }')
if [ -z "${CORE}" ]; then
  echo "NO_INSTALLED_CORE"
  exit 1
fi
python3 probes/check-frozen.py "${CORE}" "${RUNNER_TEMP}/Профиль-Ученика" "${GITHUB_WORKSPACE:-$PWD}/core/tests/fixtures/ru-short.wav"
pkill -f uchenik-core || true
osascript -e 'tell application "Ученик" to quit' >/dev/null 2>&1 || true
echo "capture ok"
exit 0
