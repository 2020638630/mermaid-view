@echo off
chcp 65001 >nul
title Mermaid Studio 控制台

set "APP_DIR=%~dp0"
set "APP_EXE=%APP_DIR%MermaidStudio.exe"

if exist "%APP_EXE%" (
    "%APP_EXE%" %*
) else (
    if exist "%APP_DIR%md_server.py" (
        python "%APP_DIR%md_server.py" %*
    ) else (
        echo [错误] 未在当前目录下找到 MermaidStudio.exe 或 md_server.py
        pause
    )
)
