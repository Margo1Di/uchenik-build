; Папка установки — латиницей. Имя окна остаётся «Ученик».
; Установщик останавливает старые файлы uchenik*.exe, чтобы их можно было заменить.
; Окно программы так не делает: чужие MCP-процессы гасит только установка.
; Знания ученика лежат отдельно от папки программы и этой установкой не стираются.
!macro NSIS_HOOK_PREINSTALL
  ExecWait 'taskkill /F /IM uchenik.exe' $0
  ExecWait 'taskkill /F /IM uchenik-core.exe' $0
  ExecWait 'powershell.exe -NoProfile -WindowStyle Hidden -Command "Get-Process | Where-Object { $$_.ProcessName -like ''uchenik*'' } | Stop-Process -Force -ErrorAction SilentlyContinue"' $0
  ExecWait 'powershell.exe -NoProfile -WindowStyle Hidden -Command "Remove-Item -LiteralPath (Join-Path $$env:LOCALAPPDATA (-join ([char]0x0423,[char]0x0447,[char]0x0435,[char]0x043D,[char]0x0438,[char]0x043A))) -Recurse -Force -ErrorAction SilentlyContinue"' $0
  StrCpy $INSTDIR "$LOCALAPPDATA\Uchenik"
  SetOutPath $INSTDIR
!macroend
