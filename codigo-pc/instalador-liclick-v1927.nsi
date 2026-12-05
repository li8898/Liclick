; Instalador de Liclick v1.9.27 (PC) - Creador: Liesky Vazquez
Unicode true
!include "MUI2.nsh"

Name "Liclick"
OutFile "..\entrega\Instalar-Liclick-v1.9.27.exe"
InstallDir "$LOCALAPPDATA\Liclick"
RequestExecutionLevel user
SetCompressor /SOLID lzma
Icon "icono.ico"
UninstallIcon "icono.ico"
VIProductVersion "1.9.27.0"
VIAddVersionKey "ProductName" "Liclick"
VIAddVersionKey "FileDescription" "Sesiones de fotografia y su edicion, estudio por estudio"
VIAddVersionKey "FileVersion" "1.9.27.0"
VIAddVersionKey "CompanyName" "Liesky Vazquez"
VIAddVersionKey "LegalCopyright" "(c) 2026 Liesky Vazquez"

!define MUI_ICON "icono.ico"
!define MUI_UNICON "icono.ico"
!define MUI_WELCOMEPAGE_TITLE "Liclick"
!define MUI_WELCOMEPAGE_TEXT "Este asistente instala Liclick en tu PC.$\r$\n$\r$\nCon Liclick organizas tus sesiones de fotografia y su edicion, estudio por estudio: metas del mes, resumen de tu edicion, estudio por estudio y sincronizacion con tu telefono por tu Wi-Fi local, sin internet.$\r$\n$\r$\nLa PC es la que guarda los datos y la aplicacion se abre en su propia ventana, no en el navegador. Empiezas con un solo estudio y, si algun dia quieres, puedes añadir otros.$\r$\n$\r$\nPulsa Siguiente para continuar."
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "$\"$INSTDIR\aplicacion.py$\""
!define MUI_FINISHPAGE_RUN_TEXT "Abrir Liclick ahora"
!define MUI_FINISHPAGE_TITLE "Instalación terminada"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Spanish"

Section "Instalar"
    SetOutPath "$INSTDIR"
    File "build-installer\servidor.py"
    File "build-installer\aplicacion.py"
    File "build-installer\icono.ico"

    SetOutPath "$INSTDIR\static"
    File /r "build-installer\static\*.*"

    SetOutPath "$INSTDIR\python"
    File /r "build-installer\python\*.*"

    SetOutPath "$INSTDIR"
    CreateShortcut "$DESKTOP\Liclick.lnk" "$INSTDIR\python\pythonw.exe" "$\"$INSTDIR\aplicacion.py$\"" "$INSTDIR\icono.ico"
    CreateDirectory "$SMPROGRAMS\Liclick"
    CreateShortcut "$SMPROGRAMS\Liclick\Liclick.lnk" "$INSTDIR\python\pythonw.exe" "$\"$INSTDIR\aplicacion.py$\"" "$INSTDIR\icono.ico"
    CreateShortcut "$SMPROGRAMS\Liclick\Liclick (navegador).lnk" "$INSTDIR\python\pythonw.exe" "$\"$INSTDIR\servidor.py$\"" "$INSTDIR\icono.ico"
    CreateShortcut "$SMPROGRAMS\Liclick\Desinstalar Liclick.lnk" "$INSTDIR\Desinstalar.exe"

    WriteUninstaller "$INSTDIR\Desinstalar.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liclick" "DisplayName" "Liclick"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liclick" "UninstallString" "$\"$INSTDIR\Desinstalar.exe$\""
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liclick" "DisplayIcon" "$INSTDIR\icono.ico"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liclick" "Publisher" "Liesky Vazquez"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liclick" "DisplayVersion" "1.9.27"
SectionEnd

Section "Uninstall"
    Delete "$DESKTOP\Liclick.lnk"
    RMDir /r "$SMPROGRAMS\Liclick"
    Delete "$INSTDIR\servidor.py"
    Delete "$INSTDIR\aplicacion.py"
    Delete "$INSTDIR\icono.ico"
    RMDir /r "$INSTDIR\static"
    RMDir /r "$INSTDIR\python"
    RMDir /r "$INSTDIR\__pycache__"
    Delete "$INSTDIR\Desinstalar.exe"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liclick"
    ; Los datos (datos.db), los respaldos y las salvas se quedan: si reinstala, todo vuelve.
    RMDir "$INSTDIR"
SectionEnd
