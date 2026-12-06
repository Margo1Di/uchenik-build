# Снимок настоящего окна после тихой установки. Пустой кадр роняет сборку.
$ErrorActionPreference = "Stop"
if ($env:OLD_SETUP -and (Test-Path $env:OLD_SETUP)) {
  Write-Output "old setup $($env:OLD_SETUP)"
  $oldInstall = Start-Process -FilePath $env:OLD_SETUP -ArgumentList "/S" -PassThru
  if (-not $oldInstall.WaitForExit(180000)) {
    Write-Output "old install timeout"
    exit 1
  }
  Start-Sleep -Seconds 2
  $oldExe = Get-ChildItem -Path $env:LOCALAPPDATA -Filter "uchenik.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($oldExe) {
    $oldProc = Start-Process -FilePath $oldExe.FullName -PassThru
    Start-Sleep -Seconds 8
    if (-not $oldProc.HasExited) {
      $oldProc.CloseMainWindow() | Out-Null
      Start-Sleep -Seconds 2
    }
  }
}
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
$preferred = Join-Path $env:LOCALAPPDATA "Uchenik\uchenik.exe"
if (Test-Path $preferred) {
  $exe = Get-Item $preferred
}
if (-not $exe) {
  Write-Output "no installed exe"
  exit 1
}
Write-Output "exe $($exe.FullName)"
Start-Process -FilePath $exe.FullName | Out-Null
Start-Sleep -Seconds 12
function Get-UchenikRuntime {
  $homes = @()
  if ($env:UCHENIK_HOME) { $homes += $env:UCHENIK_HOME }
  if ($env:APPDATA) { $homes += (Join-Path $env:APPDATA "Uchenik") }
  foreach ($home in $homes) {
    $metaPath = Join-Path $home "runtime\instance.json"
    $tokenPath = Join-Path $home "runtime\human.token"
    if ((Test-Path -LiteralPath $metaPath) -and (Test-Path -LiteralPath $tokenPath)) {
      $meta = Get-Content -LiteralPath $metaPath -Raw | ConvertFrom-Json
      $secret = (Get-Content -LiteralPath $tokenPath -Raw).Trim()
      return @{ port = [string]$meta.port; token = $secret; version = [string]$meta.version }
    }
  }
  return $null
}
$runtime = Get-UchenikRuntime
if (-not $runtime) {
  Write-Output "NO_TOKEN"
  exit 1
}
$port = $runtime.port
$token = $runtime.token
try {
  $health = Invoke-RestMethod -Uri "http://127.0.0.1:${port}/health" -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 8
} catch {
  Write-Output "HEALTH_DOWN"
  exit 1
}
if ($health.PSObject.Properties.Name -contains "token") {
  Write-Output "TOKEN_LEAK"
  exit 1
}
$expected = (Get-Content -Raw "src-tauri\tauri.conf.json" | ConvertFrom-Json).version
if ($health.name -ne "uchenik" -or $health.role -ne "human" -or $health.version -ne $expected) {
  Write-Output "FOREIGN_CORE"
  exit 1
}
Write-Output "OWN_CORE"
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
Save-Page "float" "app-float.png"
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
$auth = @{ Authorization = "Bearer $token" }
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${port}/v1/webinar" -Headers $auth -ContentType application/json -Body $start | Out-Null
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${port}/v1/capture" -Headers $auth -ContentType application/json -Body $start | Out-Null
Start-Sleep -Seconds 60
$after = Get-WindowTitles
$stop = @{ stop = $true } | ConvertTo-Json -Compress
$finish = @{ text = " " } | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${port}/v1/webinar" -Headers $auth -ContentType application/json -Body $finish | Out-Null
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${port}/v1/capture" -Headers $auth -ContentType application/json -Body $stop | Out-Null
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
$window = Get-Process -Name "uchenik" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($window) {
  $window.CloseMainWindow() | Out-Null
  Start-Sleep -Seconds 3
}
try {
  $still = Invoke-RestMethod -Uri "http://127.0.0.1:${port}/health" -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 8
} catch {
  Write-Output "KERNEL_DIED"
  exit 1
}
if ($still.version -ne $expected) {
  Write-Output "VERSION_LOST"
  exit 1
}
$cores = @(Get-Process | Where-Object { $_.ProcessName -like "uchenik-core*" })
# Одно ядро. Сборка PyInstaller onefile показывает его двумя процессами, не десятком.
if ($cores.Count -lt 1 -or $cores.Count -gt 2) {
  Write-Output ("CORE_COUNT " + $cores.Count)
  exit 1
}
$bye = @{ confirmation = $true } | ConvertTo-Json -Compress
try {
  Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${port}/v1/runtime/stop" -Headers @{ Authorization = "Bearer $token" } -ContentType application/json -Body $bye | Out-Null
} catch {
  Write-Output "STOP_FAILED"
  exit 1
}
Start-Sleep -Seconds 2
Get-Process | Where-Object { $_.ProcessName -like "uchenik*" } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
$left = @(Get-Process | Where-Object { $_.ProcessName -like "uchenik*" })
if ($left.Count -gt 0) {
  Write-Output ("CORE_LEAK " + (($left | ForEach-Object { $_.ProcessName }) -join ","))
  exit 1
}
Write-Output "NO_LEFTOVER"
exit 0
