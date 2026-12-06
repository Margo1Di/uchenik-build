; Latin install folder. The window title stays the product name.
; Before files are replaced, stop the window and core by PID from runtime/instance.json.
; 0.1.9 has no such file: stop only an exe whose path is inside the install folder.
; Never stop a process whose name or command line is mcp. Do not delete APPDATA.
!macro NSIS_HOOK_PREINSTALL
  StrCpy $INSTDIR "$LOCALAPPDATA\Uchenik"
  SetOutPath $INSTDIR
  StrCpy $R9 "$TEMP\uchenik-stop.ps1"
  FileOpen $R8 $R9 w
  FileWrite $R8 "$$ErrorActionPreference = 'SilentlyContinue'$\r$\n"
  FileWrite $R8 "function Is-Mcp($$name, $$cmd) {$\r$\n"
  FileWrite $R8 "  if ($$name -match 'mcp') { return $$true }$\r$\n"
  FileWrite $R8 "  if ($$cmd -and ($$cmd -match '(?i)(^|\s)mcp(\s|$$)')) { return $$true }$\r$\n"
  FileWrite $R8 "  return $$false$\r$\n"
  FileWrite $R8 "} #c1$\r$\n"
  FileWrite $R8 "$$dirs = New-Object System.Collections.Generic.List[string]$\r$\n"
  FileWrite $R8 "$$latin = Join-Path $$env:LOCALAPPDATA 'Uchenik'$\r$\n"
  FileWrite $R8 "$$dirs.Add($$latin)$\r$\n"
  FileWrite $R8 "$$oldName = -join ([char]0x0423,[char]0x0447,[char]0x0435,[char]0x043D,[char]0x0438,[char]0x043A)$\r$\n"
  FileWrite $R8 "$$oldDir = Join-Path $$env:LOCALAPPDATA $$oldName$\r$\n"
  FileWrite $R8 "$$dirs.Add($$oldDir)$\r$\n"
  FileWrite $R8 "$$files = New-Object System.Collections.Generic.List[string]$\r$\n"
  FileWrite $R8 "if ($$env:UCHENIK_HOME) { $$files.Add((Join-Path $$env:UCHENIK_HOME 'runtime\instance.json')) }$\r$\n"
  FileWrite $R8 "if ($$env:APPDATA) { $$files.Add((Join-Path $$env:APPDATA 'Uchenik\runtime\instance.json')) }$\r$\n"
  FileWrite $R8 "foreach ($$d in $$dirs) { $$files.Add((Join-Path $$d 'runtime\instance.json')) }$\r$\n"
  FileWrite $R8 "foreach ($$f in $$files) {$\r$\n"
  FileWrite $R8 "  if (-not (Test-Path -LiteralPath $$f)) { continue }$\r$\n"
  FileWrite $R8 "  try { $$j = Get-Content -LiteralPath $$f -Raw | ConvertFrom-Json } catch { continue }$\r$\n"
  FileWrite $R8 "  foreach ($$key in @('pid','window_pid','core_pid')) {$\r$\n"
  FileWrite $R8 "    $$val = $$j.$$key$\r$\n"
  FileWrite $R8 "    if (-not $$val) { continue }$\r$\n"
  FileWrite $R8 "    $$w = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $$val)$\r$\n"
  FileWrite $R8 "    if (-not $$w) { continue }$\r$\n"
  FileWrite $R8 "    if (Is-Mcp $$w.Name $$w.CommandLine) { continue }$\r$\n"
  FileWrite $R8 "    Stop-Process -Id $$w.ProcessId -Force -ErrorAction SilentlyContinue$\r$\n"
  FileWrite $R8 "  } #c2$\r$\n"
  FileWrite $R8 "} #c3$\r$\n"
  FileWrite $R8 "foreach ($$w in (Get-CimInstance Win32_Process)) {$\r$\n"
  FileWrite $R8 "  $$exe = $$w.ExecutablePath$\r$\n"
  FileWrite $R8 "  if (-not $$exe) { continue }$\r$\n"
  FileWrite $R8 "  $$hit = $$false$\r$\n"
  FileWrite $R8 "  foreach ($$d in $$dirs) {$\r$\n"
  FileWrite $R8 "    $$prefix = $$d.TrimEnd('\') + '\'$\r$\n"
  FileWrite $R8 "    if ($$exe.StartsWith($$prefix, [System.StringComparison]::OrdinalIgnoreCase)) { $$hit = $$true }$\r$\n"
  FileWrite $R8 "  } #c4$\r$\n"
  FileWrite $R8 "  if (-not $$hit) { continue }$\r$\n"
  FileWrite $R8 "  if (Is-Mcp $$w.Name $$w.CommandLine) { continue }$\r$\n"
  FileWrite $R8 "  Stop-Process -Id $$w.ProcessId -Force -ErrorAction SilentlyContinue$\r$\n"
  FileWrite $R8 "} #c5$\r$\n"
  FileWrite $R8 "if (Test-Path -LiteralPath $$oldDir) { Remove-Item -LiteralPath $$oldDir -Recurse -Force -ErrorAction SilentlyContinue }$\r$\n"
  FileClose $R8
  ExecWait '"$WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "$TEMP\uchenik-stop.ps1"'
!macroend
