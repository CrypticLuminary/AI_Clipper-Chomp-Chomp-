@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=..\lp09-product-alpha\.venv\Scripts\python.exe"
echo First use downloads about 3 GB of verified Qwen3-VL weights. Later runs use local files.
"%PY%" tools\local_story.py --download
if errorlevel 1 pause
