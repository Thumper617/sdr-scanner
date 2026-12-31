; SDR Scanner
; Copyright (c) 2026 M8MLA
; SPDX-License-Identifier: GPL-3.0-or-later
; See the LICENSE file for the full licence text.
;
; The Windows installer. make_installer.py runs this, and gives it:
;   VERSION   such as 1.2-W
;   FILES     the folder with all that goes in
;   OUT       the installer to make
; It goes in the user's own folder, so no admin password is needed.

Unicode true
SetCompressor /SOLID lzma
RequestExecutionLevel user

!include MUI2.nsh
!include x64.nsh
!include FileFunc.nsh

!define NAME "SDR Scanner"
!define PROGRAM "SDR Scanner.exe"
!define UNINSTALL "Software\Microsoft\Windows\CurrentVersion\Uninstall\SDR Scanner"

Name "${NAME}"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\${NAME}"     ; always here: there is no page to change it
BrandingText "${NAME} ${VERSION} by M8MLA"

!define MUI_ICON "${FILES}\icon.ico"
!define MUI_UNICON "${FILES}\icon.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\${PROGRAM}"
!define MUI_FINISHPAGE_RUN_TEXT "Open SDR Scanner"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\TESTERS.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Show how to put the dongle's driver on (needed once)"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${FILES}\LICENSE.txt"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Waits until the scanner is closed: Windows will not change a program in use.
!macro WAIT_UNTIL_CLOSED UN
Function ${UN}WaitUntilClosed
    again:
    IfFileExists "$INSTDIR\${PROGRAM}" 0 closed
    ClearErrors
    FileOpen $0 "$INSTDIR\${PROGRAM}" a
    IfErrors 0 free
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "SDR Scanner is open. Close it, then click Retry." /SD IDCANCEL IDRETRY again
    Abort
    free:
    FileClose $0
    closed:
FunctionEnd
!macroend
!insertmacro WAIT_UNTIL_CLOSED ""
!insertmacro WAIT_UNTIL_CLOSED "un."

; Only our own things, by name. A DSD-FME folder beside them is not touched.
!macro REMOVE_PROGRAM
    RMDir /r "$INSTDIR\_internal"
    RMDir /r "$INSTDIR\source"
    Delete "$INSTDIR\${PROGRAM}"
    Delete "$INSTDIR\icon.ico"
    Delete "$INSTDIR\LICENSE.txt"
    Delete "$INSTDIR\TESTERS.txt"
    Delete "$INSTDIR\HOW_IT_WORKS.txt"
    Delete "$INSTDIR\SCANNER_GUIDE.png"
    Delete "$INSTDIR\Uninstall.exe"
!macroend

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "SDR Scanner needs a 64-bit Windows." /SD IDOK
        Abort
    ${EndIf}
FunctionEnd

Section "SDR Scanner" PROGRAM_SECTION
    SectionIn RO
    Call WaitUntilClosed
    !insertmacro REMOVE_PROGRAM
    SetOutPath "$INSTDIR"
    File /r "${FILES}\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\${NAME}.lnk" "$INSTDIR\${PROGRAM}"
    CreateShortcut "$SMPROGRAMS\${NAME} guide.lnk" "$INSTDIR\SCANNER_GUIDE.png"
    WriteRegStr HKCU "${UNINSTALL}" "DisplayName" "${NAME}"
    WriteRegStr HKCU "${UNINSTALL}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINSTALL}" "Publisher" "M8MLA"
    WriteRegStr HKCU "${UNINSTALL}" "DisplayIcon" "$INSTDIR\icon.ico"
    WriteRegStr HKCU "${UNINSTALL}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "${UNINSTALL}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL}" "NoRepair" 1
    ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
    IntFmt $0 "0x%08X" $0
    WriteRegDWORD HKCU "${UNINSTALL}" "EstimatedSize" "$0"
SectionEnd

Section "Put it on the desktop too" DESKTOP_SECTION
    CreateShortcut "$DESKTOP\${NAME}.lnk" "$INSTDIR\${PROGRAM}"
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
    !insertmacro MUI_DESCRIPTION_TEXT ${PROGRAM_SECTION} "The scanner and its guide, in the Start menu."
    !insertmacro MUI_DESCRIPTION_TEXT ${DESKTOP_SECTION} "A picture on the desktop to open it with."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; The saved channels are in another folder, and stay.
Section "Uninstall"
    Call un.WaitUntilClosed
    !insertmacro REMOVE_PROGRAM
    RMDir "$INSTDIR"          ; only goes if it is empty
    Delete "$SMPROGRAMS\${NAME}.lnk"
    Delete "$SMPROGRAMS\${NAME} guide.lnk"
    Delete "$DESKTOP\${NAME}.lnk"
    DeleteRegKey HKCU "${UNINSTALL}"
SectionEnd
