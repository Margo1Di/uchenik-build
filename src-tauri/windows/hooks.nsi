; Папка установки — латиницей. Имя окна остаётся «Ученик».
!macro NSIS_HOOK_PREINSTALL
  StrCpy $INSTDIR "$LOCALAPPDATA\Uchenik"
  SetOutPath $INSTDIR
!macroend
