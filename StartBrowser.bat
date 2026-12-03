@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title Mermaid Studio - 浏览器源码版

echo ============================================================
echo   Mermaid Studio 浏览器源码版
echo   优先使用随包运行环境，无需安装第三方依赖
echo ============================================================
echo.

if not exist "%~dp0browser_launcher.py" goto incomplete
if not exist "%~dp0md_server.py" goto incomplete
if not exist "%~dp0static\index.html" goto incomplete
if exist "%~dp0runtime\python.exe" goto bundled_python

rem The launcher may exist even when no Python runtime is registered.
"%SystemRoot%\System32\where.exe" py.exe >nul 2>nul
if errorlevel 1 goto find_python
py -3 -I -S -c "import sys; raise SystemExit(not sys.version_info.__ge__((3, 10)))" >nul 2>nul
if errorlevel 1 goto find_python
py -3 -I -S -B "%~dp0browser_launcher.py" %*
goto finished

:bundled_python
"%~dp0runtime\python.exe" -I -S -c "import sys, ssl, http.server; raise SystemExit(not sys.version_info.__ge__((3, 10)))" >nul 2>nul
if errorlevel 1 goto damaged_runtime
"%~dp0runtime\python.exe" -I -S -B "%~dp0browser_launcher.py" %*
goto finished

:damaged_runtime
echo [运行环境无法启动]
echo 请确认已完整解压，且电脑为 Windows 10/11 64 位系统。
echo 不要单独移动或删除 runtime 文件夹。若有安全提示，请联系提供这个包的人核查。
pause
exit /b 1

:find_python
set "MERMAID_PYTHON="
for /f "delims=" %%P in ('"%SystemRoot%\System32\where.exe" python.exe 2^>nul') do if not defined MERMAID_PYTHON call :check_python "%%P"
if not defined MERMAID_PYTHON goto missing_python
"%MERMAID_PYTHON%" -I -S -B "%~dp0browser_launcher.py" %*
goto finished

:check_python
rem Skip the Microsoft Store execution alias, which is not an installed runtime.
if /i "%~dp1"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" exit /b
"%~1" -I -S -c "import sys; raise SystemExit(not sys.version_info.__ge__((3, 10)))" >nul 2>nul
if errorlevel 1 exit /b
set "MERMAID_PYTHON=%~1"
exit /b

:missing_python
echo [需要安装 Python]
echo 没有找到可用的 Python 3.10 或以上版本。
echo.
echo 1. 打开 https://www.python.org/downloads/windows/
echo 2. 选择 Windows installer，安装时勾选 Add Python to PATH。
echo 3. 安装完成后，重新双击本启动文件。
echo.
echo 不需要执行 pip install。详细说明见“先看这里.txt”。
pause
exit /b 1

:incomplete
echo [文件不完整] 请先对 ZIP 选择“全部解压”，再进入解压目录启动。
echo 不要直接在压缩包预览窗口内运行，也不要单独移动启动脚本。
pause
exit /b 1

:finished
set "MERMAID_EXIT=%errorlevel%"
echo.
if "%MERMAID_EXIT%"=="0" (echo 服务已退出，可以关闭这个窗口。) else (echo 启动未完成，请保留上方错误信息并联系提供这个包的人。)
pause
exit /b %MERMAID_EXIT%
