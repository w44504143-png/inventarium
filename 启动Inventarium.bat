@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 goto use_py
where python >nul 2>nul
if %errorlevel%==0 goto use_python

echo [错误] 未检测到 Python 3.11 或更高版本。
echo 请先从 https://www.python.org/downloads/ 安装 Python，并勾选 Add Python to PATH。
pause
exit /b 1

:use_py
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 goto version_error
if not exist "venv\Scripts\python.exe" (
  echo 正在创建项目专用 Python 环境……
  py -3 -m venv venv || goto venv_error
)
goto run_venv

:use_python
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 goto version_error
if not exist "venv\Scripts\python.exe" (
  echo 正在创建项目专用 Python 环境……
  python -m venv venv || goto venv_error
)
goto run_venv

:run_venv
"venv\Scripts\python.exe" -c "import tkinter, PIL, barcode, code128" >nul 2>nul
if errorlevel 1 (
  echo 正在安装项目依赖，请稍候……
  "venv\Scripts\python.exe" -m pip install -r requirements.txt || goto dependency_error
)
"venv\Scripts\python.exe" inventarium.py
goto end

:version_error
echo [错误] Python 版本过低，需要 Python 3.11 或更高版本。
pause
exit /b 1

:dependency_error
echo [错误] 依赖安装失败，请检查网络后运行：python -m pip install -r requirements.txt
pause
exit /b 1

:venv_error
echo [错误] 无法创建 venv。请重新安装 Python，并确保安装了 pip 和 venv。
pause
exit /b 1

:end
endlocal
