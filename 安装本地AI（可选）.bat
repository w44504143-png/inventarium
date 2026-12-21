@echo off
setlocal
chcp 65001 >nul
set "OLLAMA_EXE=ollama"

where ollama >nul 2>nul
if %errorlevel%==0 goto pull_model
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
  set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
  goto pull_model
)

where winget >nul 2>nul
if errorlevel 1 goto no_winget

echo 正在通过 winget 安装 Ollama……
winget install --id Ollama.Ollama -e --accept-package-agreements --accept-source-agreements
if errorlevel 1 goto install_error
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"

:pull_model
echo 正在下载 Qwen3 4B（约 2.5GB），请保持网络连接……
"%OLLAMA_EXE%" pull qwen3:4b
if errorlevel 1 goto pull_error
echo.
echo [完成] 本地 AI 已安装。Inventarium 无需 API Key。
echo 模型：qwen3:4b
echo 地址：http://localhost:11434/v1/responses
pause
exit /b 0

:no_winget
echo [错误] 未找到 winget。请从 https://ollama.com/download/windows 手动安装 Ollama，
echo 然后在 CMD 中执行：ollama pull qwen3:4b
pause
exit /b 1

:install_error
echo [错误] Ollama 安装失败，请手动下载安装后重试。
pause
exit /b 1

:pull_error
echo [错误] 模型下载失败。请确认 Ollama 正在运行，然后执行：ollama pull qwen3:4b
pause
exit /b 1
