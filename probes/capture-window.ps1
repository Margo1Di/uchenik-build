# Снимок настоящего окна после тихой установки. Пустой кадр роняет сборку.
$ErrorActionPreference = "Stop"
$upgradeMarker = $null
$oldPids = @()
if ($env:OLD_SETUP -and (Test-Path $env:OLD_SETUP)) {
  Write-Output "old setup $($env:OLD_SETUP)"
  $oldInstall = Start-Process -FilePath $env:OLD_SETUP -ArgumentList "/S" -PassThru
  if (-not $oldInstall.WaitForExit(180000)) {
    Write-Output "old install timeout"
    exit 1
  }
  Start-Sleep -Seconds 2
  $oldExe = Get-ChildItem -Path $env:LOCALAPPDATA -Filter "uchenik.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $oldExe) {
    Write-Output "OLD_EXE_MISSING"
    exit 1
  }
  $dataHome = if ($env:UCHENIK_HOME) { $env:UCHENIK_HOME } else { Join-Path $env:APPDATA "Uchenik" }
  New-Item -ItemType Directory -Force -Path $dataHome | Out-Null
  $upgradeMarker = Join-Path $dataHome "upgrade-keep.txt"
  Set-Content -LiteralPath $upgradeMarker -Value "keep-uchenik-data" -Encoding ascii
  Start-Process -FilePath $oldExe.FullName | Out-Null
  Start-Sleep -Seconds 8
  $oldDir = $oldExe.DirectoryName
  $oldPids = @(Get-CimInstance Win32_Process | ForEach-Object {
    $exePath = $_.ExecutablePath
    if (-not $exePath) { return }
    if (-not $exePath.StartsWith($oldDir, [System.StringComparison]::OrdinalIgnoreCase)) { return }
    $cmd = $_.CommandLine
    if ($cmd -and ($cmd -match '(?i)(^|\s)mcp(\s|$)')) { return }
    if ($_.Name -match 'mcp') { return }
    $_.ProcessId
  })
  if ($oldPids.Count -lt 1) {
    Write-Output "OLD_NOT_RUNNING"
    exit 1
  }
  Write-Output ("OLD_RUNNING " + ($oldPids -join ","))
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
if ($oldPids.Count -gt 0) {
  $alive = @()
  foreach ($id in $oldPids) {
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) { $alive += $id }
  }
  if ($alive.Count -gt 0) {
    Write-Output ("OLD_PROCESS " + ($alive -join ","))
    exit 1
  }
  Write-Output "OLD_STOPPED"
}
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
$portFile = Join-Path $env:TEMP "uchenik-port.txt"
$tokenFile = Join-Path $env:TEMP "uchenik-token.txt"
$health = $null
$token = ""
$lastError = "NO_TOKEN"
$deadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $deadline) {
  $port = "8765"
  if (Test-Path $portFile) { $port = (Get-Content $portFile -Raw).Trim() }
  if (Test-Path $tokenFile) {
    $token = (Get-Content $tokenFile -Raw).Trim()
    $savedProxy = [System.Net.WebRequest]::DefaultWebProxy
    [System.Net.WebRequest]::DefaultWebProxy = $null
    try {
      $health = Invoke-RestMethod -Uri "http://127.0.0.1:${port}/health" -TimeoutSec 5
      if ($health.name -eq "uchenik" -and $health.token -eq $token) { break }
      $lastError = "FOREIGN_CORE"
      $health = $null
    } catch {
      $lastError = $_.Exception.Message
      if ($lastError.Length -gt 160) { $lastError = $lastError.Substring(0, 160) }
      $health = $null
    } finally {
      [System.Net.WebRequest]::DefaultWebProxy = $savedProxy
    }
  }
  Start-Sleep -Seconds 2
}
if (-not $health) {
  Write-Output ("HEALTH_DOWN " + $lastError)
  exit 1
}
if ($health.name -ne "uchenik" -or $health.token -ne $token) {
  Write-Output "FOREIGN_CORE"
  exit 1
}
Write-Output "OWN_CORE"
if ($upgradeMarker) {
  if (-not (Test-Path -LiteralPath $upgradeMarker)) {
    Write-Output "DATA_LOST"
    exit 1
  }
  $kept = (Get-Content -LiteralPath $upgradeMarker -Raw).Trim()
  if ($kept -ne "keep-uchenik-data") {
    Write-Output "DATA_LOST"
    exit 1
  }
  foreach ($id in $oldPids) {
    $still = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($still) {
      Write-Output "OLD_PROCESS $id"
      exit 1
    }
  }
  Write-Output ("UPGRADE_OK " + $health.version)
}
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
function Stop-UchenikApps {
  for ($round = 0; $round -lt 8; $round++) {
    $ids = @(Get-CimInstance Win32_Process | Where-Object {
      $_.Name -match "uchenik" -and $_.Name -notmatch "mcp" -and -not ($_.CommandLine -and $_.CommandLine -match "(?i)(^|\s)mcp(\s|$)")
    } | Select-Object -ExpandProperty ProcessId)
    if ($ids.Count -eq 0) { return }
    foreach ($id in $ids) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
  }
}
function Wait-Core {
  $found = $false
  $deadline = (Get-Date).AddSeconds(40)
  $portFile = Join-Path $env:TEMP "uchenik-port.txt"
  $tokenFile = Join-Path $env:TEMP "uchenik-token.txt"
  while ((Get-Date) -lt $deadline) {
    if ((Test-Path $portFile) -and (Test-Path $tokenFile)) {
      $readyPort = (Get-Content $portFile -Raw).Trim()
      $readyToken = (Get-Content $tokenFile -Raw).Trim()
      $savedProxy = [System.Net.WebRequest]::DefaultWebProxy
      [System.Net.WebRequest]::DefaultWebProxy = $null
      try {
        $ready = Invoke-RestMethod -Uri "http://127.0.0.1:${readyPort}/health" -TimeoutSec 4
        if ($ready.name -eq "uchenik" -and $ready.token -eq $readyToken) { $found = $true; break }
      } catch {
      } finally {
        [System.Net.WebRequest]::DefaultWebProxy = $savedProxy
      }
    }
    Start-Sleep -Seconds 2
  }
  return $found
}
function Save-Page([string]$Page, [string]$FileName) {
  $portFile = Join-Path $env:TEMP "uchenik-port.txt"
  $tokenFile = Join-Path $env:TEMP "uchenik-token.txt"
  $up = $false
  foreach ($attempt in 1, 2) {
    Stop-UchenikApps
    Remove-Item -LiteralPath $portFile, $tokenFile -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $env:UCHENIK_START_PAGE = $Page
    Start-Process -FilePath $exe.FullName | Out-Null
    if (Wait-Core) { $up = $true; break }
  }
  if (-not $up) {
    Write-Output "HEALTH_DOWN $Page"
    exit 1
  }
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
$listenPort = "8765"
$listenFile = Join-Path $env:TEMP "uchenik-port.txt"
if (Test-Path $listenFile) { $listenPort = (Get-Content $listenFile -Raw).Trim() }
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${listenPort}/v1/webinar" -ContentType application/json -Body $start | Out-Null
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${listenPort}/v1/capture" -ContentType application/json -Body $start | Out-Null
Start-Sleep -Seconds 60
$after = Get-WindowTitles
$stop = @{ stop = $true } | ConvertTo-Json -Compress
$finish = @{ text = " " } | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${listenPort}/v1/webinar" -ContentType application/json -Body $finish | Out-Null
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:${listenPort}/v1/capture" -ContentType application/json -Body $stop | Out-Null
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
  if (-not $window.HasExited) { Stop-Process -Id $window.Id -Force }
}
Start-Sleep -Seconds 2
$left = @(Get-Process | Where-Object { $_.ProcessName -like "uchenik*" })
if ($left.Count -gt 0) {
  Write-Output ("CORE_LEAK " + (($left | ForEach-Object { $_.ProcessName }) -join ","))
  exit 1
}
Write-Output "NO_LEFTOVER"
exit 0
