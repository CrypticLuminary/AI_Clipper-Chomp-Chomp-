@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Chomp-Chomp Studio
set "ROOT=%~dp0"
if not exist "%ROOT%tools\start_studio.py" set "ROOT=%~dp0chomp-chomp\recovery-r01-framecraft\"
if not exist "%ROOT%tools\start_studio.py" if defined CHOMP_HOME set "ROOT=%CHOMP_HOME%\"
if not exist "%ROOT%tools\start_studio.py" set "ROOT=D:\AI _Clipper\chomp-chomp\recovery-r01-framecraft\"
if not exist "%ROOT%tools\start_studio.py" (
  echo Studio files not found. Extract the complete source ZIP before opening Start-Chomp.cmd.
  goto failed
)
cd /d "%ROOT%" || goto failed
echo Starting Chomp-Chomp Studio...
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set "BOOT="
for %%P in ("outputs\studio-env\Scripts\python.exe" ".venv\Scripts\python.exe" "..\lp09-product-alpha\.venv\Scripts\python.exe" "D:\AI _Clipper\chomp-chomp\lp09-product-alpha\.venv\Scripts\python.exe") do if not defined BOOT if exist "%%~fP" (
  "%%~fP" -I -c "import sys; assert sys.version_info >= (3,11)" >nul 2>nul
  if not errorlevel 1 set "BOOT=%%~fP"
)
if defined BOOT goto launch
where uv.exe >nul 2>nul
if not errorlevel 1 (
  uv run --no-project --python 3.13 --no-sync python -I tools\start_studio.py %*
  if errorlevel 1 goto failed
  exit /b 0
)
py -3 -I -c "import sys; assert sys.version_info >= (3,11)" >nul 2>nul
if not errorlevel 1 (
  py -3 -I tools\start_studio.py %*
  if errorlevel 1 goto failed
  exit /b 0
)
python -I -c "import sys; assert sys.version_info >= (3,11)" >nul 2>nul
if errorlevel 1 (
  echo Install Python 3.11 or newer, or uv, then open this file again.
  goto failed
)
set "BOOT=python"
:launch
"%BOOT%" -I tools\start_studio.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Studio could not start. See the message above.
if /i not "%~1"=="--check" pause
exit /b 1
