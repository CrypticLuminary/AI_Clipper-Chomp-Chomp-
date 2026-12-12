@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\lp09-product-alpha\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Create a Python environment first. See docs\batch-editor.md
  pause
  exit /b 1
)
if exist "outputs\youtube\Scripts\yt-dlp.exe" set "PATH=%CD%\outputs\youtube\Scripts;%PATH%"
if not defined CHOMP_STUDIO_MINILM if exist "..\cycle3-evolution\models\minilm\tokenizer.json" set "CHOMP_STUDIO_MINILM=%CD%\..\cycle3-evolution\models\minilm"
if not defined CHOMP_YOLOX if exist "..\..\multiclip-research\repos\OpenClipper\src-tauri\resources\models\clipper-vision\yolox_s.onnx" set "CHOMP_YOLOX=%CD%\..\..\multiclip-research\repos\OpenClipper\src-tauri\resources\models\clipper-vision\yolox_s.onnx"
"%PY%" -m chomp.studio.desktop
if errorlevel 1 pause
