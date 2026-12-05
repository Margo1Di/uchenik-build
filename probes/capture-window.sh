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
import struct, sys, zlib
from pathlib import Path
data = Path("app-window.png").read_bytes()
if data[:8] != b"\x89PNG\r\n\x1a\n":
    print("not a png")
    sys.exit(4)
pos = 8
width = height = color = None
idat = b""
while pos + 8 <= len(data):
    length = struct.unpack(">I", data[pos:pos + 4])[0]
    kind = data[pos + 4:pos + 8]
    chunk = data[pos + 8:pos + 8 + length]
    if kind == b"IHDR":
        width, height, _bit, color = struct.unpack(">IIBB", chunk[:10])
    elif kind == b"IDAT":
        idat += chunk
    elif kind == b"IEND":
        break
    pos += 12 + length
raw = zlib.decompress(idat)
channels = {2: 3, 6: 4}.get(color)
if not channels or not width or not height:
    print(f"unsupported png color {color}")
    sys.exit(4)
stride = width * channels
rows = []
index = 0
for _ in range(height):
    index += 1
    rows.append(raw[index:index + stride])
    index += stride
samples = []
for y in range(height // 5, max(height // 5 + 1, height * 4 // 5), 12):
    row = rows[y]
    for x in range(width // 5, width * 4 // 5, 12):
        i = x * channels
        samples.append(sum(row[i:i + 3]) / 3)
mean = sum(samples) / max(1, len(samples))
print(f"center_luma {mean:.1f} size {width}x{height}")
if mean < 12:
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
if len(data) < 20000:
    print("CONNECT_SCREEN_TOO_SMALL")
    sys.exit(6)
PY
pkill -f uchenik-core || true
osascript -e 'tell application "Ученик" to quit' >/dev/null 2>&1 || true
echo "capture ok"
exit 0
