@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Chomp-Chomp Studio - verified GPU runtime
set "ROOT=%~dp0"
set "GPU=%ROOT%outputs\gpu-runtime"
set "CHOMP_ASR_GPU_RUNTIME="
set "CHOMP_LLAMA_GPU_RUNTIME="
set "CHOMP_GPU_LAUNCHER="
if exist "%GPU%\asr\gpu-ready.json" if exist "%GPU%\asr\cudnn-9.10.2.21\nvidia\cudnn\bin\cudnn64_9.dll" if exist "%GPU%\llama\b13099\bin\cublas64_12.dll" set "CHOMP_ASR_GPU_RUNTIME=1"
if exist "%GPU%\llama\b13099\gpu-ready.json" if exist "%GPU%\llama\b13099\bin\llama-server.exe" if exist "%GPU%\llama\b13099\bin\ggml-cuda.dll" set "CHOMP_LLAMA_GPU_RUNTIME=1"
if defined CHOMP_LLAMA_GPU_RUNTIME set "CHOMP_LLAMA_SERVER=%GPU%\llama\b13099\bin\llama-server.exe"
if defined CHOMP_LLAMA_GPU_RUNTIME if exist "%ROOT%..\..\r02-1-checkpoint\llama\llama-server.exe" set "CHOMP_LLAMA_CPU_SERVER=%ROOT%..\..\r02-1-checkpoint\llama\llama-server.exe"
if defined CHOMP_ASR_GPU_RUNTIME set "CHOMP_GPU_LAUNCHER=1"
if defined CHOMP_LLAMA_GPU_RUNTIME set "CHOMP_GPU_LAUNCHER=1"
if not defined CHOMP_GPU_LAUNCHER (
  echo No verified project-local GPU runtime was found. Use Start-Chomp.cmd for normal CPU operation.
  if /i not "%~1"=="--check" pause
  exit /b 1
)
if not defined CHOMP_ASR_CPU_THREADS set "CHOMP_ASR_CPU_THREADS=4"
if defined CHOMP_ASR_GPU_RUNTIME (
  echo CUDA Whisper available: select CUDA with CPU fallback in Advanced settings.
) else (
  echo CUDA Whisper not verified. Keep Whisper device set to CPU.
)
if defined CHOMP_LLAMA_GPU_RUNTIME (
  echo Verified local GPU story runtime enabled for supported model settings.
) else (
  echo GPU story runtime not verified. Existing CPU story runtime remains available.
)
echo Select GPU hardware profile for compatible hardware video encoding.
echo Runtime settings are limited to this launch; Start-Chomp.cmd remains the normal launcher.
call "%ROOT%Start-Chomp.cmd" %*
exit /b %ERRORLEVEL%
