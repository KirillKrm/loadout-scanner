@echo off
cd /d "%~dp0.."
"%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /optimize+ /out:"Loadout Scanner.exe" /win32icon:assets\icon.ico /win32manifest:launcher\app.manifest /r:System.Windows.Forms.dll launcher\Launcher.cs
