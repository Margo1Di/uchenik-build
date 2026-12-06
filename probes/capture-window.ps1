# Снимок настоящего окна после тихой установки. Пустой кадр роняет сборку.
$ErrorActionPreference = "Stop"
$setup = Get-ChildItem -Path "src-tauri\target\release\bundle" -Filter "*.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $setup) {
  Write-Output "no setup"
  exit 1
}
Write-Output "setup $($setup.FullName)"
$install = Start-Process -FilePath $setup.FullName -ArgumentList "/S" -PassThru
if (-not $install.WaitForExit(120000)) {
  Write-Output "install timeout"
  exit 1
}
Start-Sleep -Seconds 2
$roots = @($env:LOCALAPPDATA, $env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { $_ }
$exe = $null
foreach ($root in $roots) {
  $exe = Get-ChildItem -Path $root -Filter "*.exe" -Recurse -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match "^(Uchenik|uchenik|Ученик)\.exe$" } |
    Select-Object -First 1
  if ($exe) { break }
}
if (-not $exe) {
  Write-Output "no installed exe"
  exit 1
}
Write-Output "exe $($exe.FullName)"
Start-Process -FilePath $exe.FullName | Out-Null
Start-Sleep -Seconds 12
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$graphics = [System.Drawing.Graphics]::FromImage($bmp)
$graphics.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$out = Join-Path (Get-Location) "app-window.png"
$bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Output "saved $out $($bounds.Width)x$($bounds.Height)"
if ((Get-Item $out).Length -lt 20000) {
  Write-Output "SCREENSHOT_TOO_SMALL $out"
  exit 1
}
Get-Process | Where-Object { $_.ProcessName -match "uchenik" } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1
function Save-Page([string]$Page, [string]$FileName) {
  Get-Process | Where-Object { $_.ProcessName -match "uchenik" } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
  $env:UCHENIK_START_PAGE = $Page
  Start-Process -FilePath $exe.FullName | Out-Null
  Start-Sleep -Seconds 8
  $shot = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
  $pen = [System.Drawing.Graphics]::FromImage($shot)
  $pen.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
  $path = Join-Path (Get-Location) $FileName
  $shot.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
  $pen.Dispose()
  $shot.Dispose()
  $length = (Get-Item $path).Length
  Write-Output "saved $path $length"
  if ($length -lt 20000) {
    Write-Output "SCREENSHOT_TOO_SMALL $path"
    exit 1
  }
}
Save-Page "learning" "app-learning.png"
python probes/check-catalog.py
if ($LASTEXITCODE -ne 0) { Write-Output "CATALOG_MISSING"; exit 1 }
Save-Page "chat" "app-chat.png"
Save-Page "knowledge" "app-knowledge.png"
Save-Page "notes" "app-notes.png"
Save-Page "skills" "app-skills.png"
Save-Page "development" "app-development.png"
Save-Page "connect" "app-connect.png"
Save-Page "telegram" "app-telegram.png"
Save-Page "settings" "app-settings.png"
Save-Page "activity" "app-activity.png"
Save-Page "ready" "app-home-ready.png"
Save-Page "shtirlits" "app-shtirlits.png"
python probes/check-actions.py
if ($LASTEXITCODE -ne 0) { Write-Output "ACTIONS_FAILED"; exit 1 }
function Get-WindowTitles {
  $rows = @()
  Get-Process | Where-Object { $_.MainWindowTitle } | ForEach-Object { $rows += ($_.ProcessName + "=" + $_.MainWindowTitle) }
  return $rows
}
$before = Get-WindowTitles
$start = @{ start = $true } | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/v1/webinar -ContentType application/json -Body $start | Out-Null
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/v1/capture -ContentType application/json -Body $start | Out-Null
Start-Sleep -Seconds 60
$after = Get-WindowTitles
$stop = @{ stop = $true } | ConvertTo-Json -Compress
$finish = @{ text = " " } | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/v1/webinar -ContentType application/json -Body $finish | Out-Null
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8765/v1/capture -ContentType application/json -Body $stop | Out-Null
$bad = "powershell","cmd","python","ffmpeg","conhost","WindowsTerminal"
$fresh = @()
foreach ($row in $after) {
  if ($before -notcontains $row) {
    foreach ($name in $bad) {
      if ($row.StartsWith($name)) { $fresh += $row }
    }
  }
}
if ($fresh.Count -gt 0) {
  Write-Output ("CONSOLE_WINDOW " + ($fresh -join ", "))
  exit 1
}
$core = Get-ChildItem -Path $exe.DirectoryName -Filter "*uchenik-core*.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $core) {
  Write-Output "NO_INSTALLED_CORE"
  exit 1
}
$wav = Join-Path (Get-Location) "core\tests\fixtures\ru-short.wav"
python probes/check-frozen.py $core.FullName $env:TEMP $wav
if ($LASTEXITCODE -ne 0) { Write-Output "INSTALLED_CHECK_FAILED"; exit 1 }
Get-Process | Where-Object { $_.ProcessName -match "uchenik" } | Stop-Process -Force -ErrorAction SilentlyContinue
exit 0
