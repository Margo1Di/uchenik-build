#!/bin/bash
# Снимок окна Ученика. Старые запросы системы закрываем до запуска.
# Новый запрос локальной сети или чёрный кадр роняют шаг.
set -euo pipefail
APP=$(find src-tauri/target/release/bundle/macos -name '*.app' -type d | head -n 1)
if [ -z "${APP}" ]; then
  echo "no app bundle"
  exit 1
fi
echo "app ${APP}"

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

osascript -e 'tell application "Ученик" to quit' >/dev/null 2>&1 || true
pkill -f uchenik-core || true
sleep 1
BIN="${APP}/Contents/MacOS/uchenik"
if [ ! -x "${BIN}" ]; then
  BIN=$(find "${APP}/Contents/MacOS" -type f -perm -111 | head -n 1)
fi
echo "connect via ${BIN}"
UCHENIK_START_PAGE=connect "${BIN}" >/tmp/uchenik-connect.log 2>&1 &
sleep 8
/tmp/list-windows > window-list.txt 2>/tmp/list-windows.err || true
if awk -F '\t' 'BEGIN{bad=0} tolower($3)=="python" || index(tolower($0), "local network") || index(tolower($0), "allow \"python\"") || index($0, "найти устройства") || $3=="UserNotificationCenter" {bad=1} END{exit !bad}' window-list.txt; then
  echo "LOCAL_NETWORK_PROMPT"
  exit 2
fi
screencapture -x app-connect.png
cp app-connect.png /tmp/app-connect-src.png
python3 - <<'PY'
import pathlib, sys
src = pathlib.Path("/tmp/app-connect-src.png")
path = pathlib.Path("app-connect.png")
if not path.exists() and src.exists():
    path.write_bytes(src.read_bytes())
data = path.read_bytes()
print(f"connect png {len(data)}")
if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 20000:
    print("CONNECT_SCREEN_TOO_SMALL")
    sys.exit(6)
PY
pkill -f uchenik-core || true
osascript -e 'tell application "Ученик" to quit' >/dev/null 2>&1 || true
echo "capture ok"
exit 0
