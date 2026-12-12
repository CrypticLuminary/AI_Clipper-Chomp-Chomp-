@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul || (echo Install uv first. & pause & exit /b 1)
if not exist "outputs\youtube\Scripts\python.exe" (
  uv venv "outputs\youtube" --python 3.13
  if errorlevel 1 goto failed
)
uv pip install --upgrade --python "outputs\youtube\Scripts\python.exe" "yt-dlp[default]"
if errorlevel 1 goto failed
"outputs\youtube\Scripts\yt-dlp.exe" --version
if errorlevel 1 goto failed
echo Restart Chomp-Chomp Studio to use YouTube import. Deno or a supported Node.js is required.
pause
exit /b 0
:failed
echo Setup failed. Check the internet connection. File import still works.
pause
exit /b 1
