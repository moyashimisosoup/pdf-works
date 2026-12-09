Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
Name "PDF Works"
OutFile "PDFWorks-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\PDF Works"
RequestExecutionLevel user
SetCompressor zlib
SetOverwrite off
VIProductVersion "5.0.10.0"
VIAddVersionKey /LANG=1041 "ProductName" "PDF Works"
VIAddVersionKey /LANG=1041 "FileDescription" "PDF Works Setup"
VIAddVersionKey /LANG=1041 "FileVersion" "5.0.10-preview"
VIAddVersionKey /LANG=1041 "LegalCopyright" "PDF Works contributors"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PDFWorks-APP005"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "PDF Works セットアップ"
!define MUI_WELCOMEPAGE_TEXT "PDF Works v5.0.10-preview を現在のユーザー専用フォルダへインストールします。$\r$\nPythonやネット接続は不要です。既存のPDF・設定・更新済みバージョンには触れません。$\r$\n未署名の評価版です。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Japanese"

!macro GuardFunctions P
Function ${P}Fail
  IfSilent +2
  MessageBox MB_ICONSTOP "安全な処理条件を満たしていません。既存のインストール、実行中のPDF Works、フォルダまたはショートカットを確認してください。"
  SetErrorLevel 2
  Quit
FunctionEnd

Function ${P}CheckPath
  StrCpy $1 $0
  loop:
    System::Call 'kernel32::GetFileAttributesW(w r1)i.r2'
    ${If} $2 != -1
      IntOp $3 $2 & 0x400
      ${If} $3 != 0
        Call ${P}Fail
      ${EndIf}
    ${EndIf}
    ${GetParent} "$1" $2
    ${If} $2 != ""
    ${AndIf} $2 != $1
      StrCpy $1 $2
      Goto loop
    ${EndIf}
FunctionEnd

Function ${P}Guard
  SetShellVarContext current
  SetRegView 64
  ${IfNot} ${RunningX64}
    Call ${P}Fail
  ${EndIf}
  GetFullPathName $0 "$INSTDIR"
  GetFullPathName $4 "$LOCALAPPDATA\Programs\PDF Works"
  ${If} $0 != $4
    Call ${P}Fail
  ${EndIf}
  Call ${P}CheckPath
  ${GetRoot} "$INSTDIR" $0
  StrCpy $0 "$0\"
  System::Call 'kernel32::GetDriveTypeW(w r0)i.r2'
  ${If} $2 != 3
    Call ${P}Fail
  ${EndIf}
  System::Call 'kernel32::CreateMutexW(p 0,i 0,w "Local\PDFWorks-APP005")p.r8 ?e'
  Pop $0
  ${If} $8 = 0
  ${OrIf} $0 = 183
    Call ${P}Fail
  ${EndIf}
FunctionEnd
!macroend
!insertmacro GuardFunctions ""
!insertmacro GuardFunctions "un."

Function .onInit
  Call Guard
  ReadRegStr $0 HKCU "${KEY}" "InstallLocation"
  ${If} $0 != ""
    Call Fail
  ${EndIf}
  StrCpy $0 "$INSTDIR"
  System::Call 'kernel32::GetFileAttributesW(w r0)i.r2'
  ${If} $2 != -1
    Call Fail
  ${EndIf}
  StrCpy $0 "$SMPROGRAMS\PDF Works.lnk"
  Call CheckPath
  IfFileExists "$SMPROGRAMS\PDF Works.lnk" 0 +2
  Call Fail
  StrCpy $0 "$DESKTOP\PDF Works.lnk"
  Call CheckPath
  IfFileExists "$DESKTOP\PDF Works.lnk" 0 +2
  Call Fail
FunctionEnd

Section "PDF Works（本体）" Main
  SectionIn RO
  StrCpy $0 "$INSTDIR"
  Call CheckPath
  System::Call 'kernel32::GetFileAttributesW(w r0)i.r2'
  ${If} $2 != -1
    Call Fail
  ${EndIf}
  ClearErrors
  CreateDirectory "$INSTDIR"
  IfErrors 0 +2
  Call Fail
  !include "install-files.nsh"
  SetOutPath "$INSTDIR"
  ClearErrors
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfErrors 0 +2
  Call Fail
  ClearErrors
  CreateShortCut "$SMPROGRAMS\PDF Works.lnk" "$INSTDIR\PDFWorks.exe" "" "$INSTDIR\PDFWorks.exe"
  IfErrors 0 +2
  Call Fail
  WriteRegStr HKCU "${KEY}" "DisplayName" "PDF Works"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "5.0.10-preview"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\PDFWorks.exe"
  WriteRegStr HKCU "${KEY}" "Publisher" "PDF Works contributors"
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

Section "デスクトップにショートカットを作成" Desktop
  StrCpy $0 "$DESKTOP\PDF Works.lnk"
  Call CheckPath
  IfFileExists "$DESKTOP\PDF Works.lnk" skip_desktop
  ClearErrors
  CreateShortCut "$DESKTOP\PDF Works.lnk" "$INSTDIR\PDFWorks.exe" "" "$INSTDIR\PDFWorks.exe"
  IfErrors skip_desktop
  WriteRegDWORD HKCU "${KEY}" "DesktopShortcut" 1
  skip_desktop:
SectionEnd

Function un.onInit
  Call un.Guard
  ReadRegStr $0 HKCU "${KEY}" "InstallLocation"
  ${If} $0 != $INSTDIR
    Call un.Fail
  ${EndIf}
FunctionEnd

Section "Uninstall"
  !include "uninstall-check.nsh"
  StrCpy $0 "$SMPROGRAMS\PDF Works.lnk"
  Call un.CheckPath
  StrCpy $0 "$DESKTOP\PDF Works.lnk"
  Call un.CheckPath
  !include "uninstall-files.nsh"
  Delete "$SMPROGRAMS\PDF Works.lnk"
  ReadRegDWORD $0 HKCU "${KEY}" "DesktopShortcut"
  ${If} $0 = 1
    Delete "$DESKTOP\PDF Works.lnk"
  ${EndIf}
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
