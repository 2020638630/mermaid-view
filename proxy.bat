@echo off
chcp 65001 >nul
set PROXY=http://127.0.0.1:7897

if "%1"=="on" (
    git config http.proxy %PROXY%
    git config https.proxy %PROXY%
    echo [OK] 已设置代理 %PROXY%
    goto :show
)
if "%1"=="off" (
    git config --unset http.proxy 2>nul
    git config --unset https.proxy 2>nul
    echo [OK] 已清除代理
    goto :show
)

echo 用法: proxy.bat [on^|off]
echo   on   设置代理 %PROXY%
echo   off  清除代理
goto :show

:show
echo.
for /f "tokens=1* delims==" %%a in ('git config --local --list 2^>nul ^| findstr "proxy"') do (
    echo 当前: %%a=%%b
)
pause
