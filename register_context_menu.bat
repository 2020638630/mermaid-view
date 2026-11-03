@echo off
chcp 65001 >nul
title Mermaid Studio - 注册 Windows 右键菜单

:: 获取当前批处理脚本所在完整绝对路径
set "APP_DIR=%~dp0"
set "APP_EXE=%APP_DIR%MermaidStudio.exe"
set "APP_ICO=%APP_DIR%assets\icon.ico"

:: 如果同级没有 MermaidStudio.exe，尝试源码模式
if not exist "%APP_EXE%" (
    if exist "%APP_DIR%md_server.py" (
        set "APP_EXE=python \"%APP_DIR%md_server.py\""
    ) else (
        echo [错误] 未在当前目录下找到 MermaidStudio.exe 或 md_server.py！
        echo 路径: %APP_DIR%
        pause
        exit /b 1
    )
)

echo ============================================================
echo   Mermaid Studio - Windows 关联右键菜单注册器
echo ============================================================
echo.
echo 正在向当前用户注册表注册右键菜单...
echo 应用程序路径: %APP_EXE%
echo.

:: 1. 注册针对所有文件的通用右键菜单（支持在任意 .md / .mmd / 文本文件上右键）
set "REG_BASE_FILE=HKCU\Software\Classes\*\shell\MermaidStudio"
reg add "%REG_BASE_FILE%" /ve /d "使用 Mermaid Studio 实时预览" /f >nul
if exist "%APP_ICO%" (
    reg add "%REG_BASE_FILE%" /v "Icon" /d "\"%APP_ICO%\"" /f >nul
)
reg add "%REG_BASE_FILE%\command" /ve /d "\"%APP_EXE%\" \"%%1\"" /f >nul

:: 2. 注册针对 .md 扩展名的特定文件关联
set "REG_MD=HKCU\Software\Classes\SystemFileAssociations\.md\shell\MermaidStudio"
reg add "%REG_MD%" /ve /d "使用 Mermaid Studio 实时预览" /f >nul
if exist "%APP_ICO%" (
    reg add "%REG_MD%" /v "Icon" /d "\"%APP_ICO%\"" /f >nul
)
reg add "%REG_MD%\command" /ve /d "\"%APP_EXE%\" \"%%1\"" /f >nul

:: 3. 注册针对 .mmd 扩展名的特定文件关联
set "REG_MMD=HKCU\Software\Classes\SystemFileAssociations\.mmd\shell\MermaidStudio"
reg add "%REG_MMD%" /ve /d "使用 Mermaid Studio 实时预览" /f >nul
if exist "%APP_ICO%" (
    reg add "%REG_MMD%" /v "Icon" /d "\"%APP_ICO%\"" /f >nul
)
reg add "%REG_MMD%\command" /ve /d "\"%APP_EXE%\" \"%%1\"" /f >nul

echo [成功] 右键菜单已成功注册到当前用户 (HKCU)！
echo 现在您可以在任意 .md 或 .mmd 文件上单击右键，选择：
echo   「使用 Mermaid Studio 实时预览」
echo.
echo 如需取消右键关联，随时运行 unregister_context_menu.bat 即可。
echo.
pause
