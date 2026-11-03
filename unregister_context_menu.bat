@echo off
chcp 65001 >nul
title Mermaid Studio - 清除 Windows 右键菜单

echo ============================================================
echo   Mermaid Studio - Windows 关联右键菜单清理器
echo ============================================================
echo.
echo 正在清除当前用户的右键关联注册表项...
echo.

:: 1. 删除通用右键菜单
reg delete "HKCU\Software\Classes\*\shell\MermaidStudio" /f >nul 2>&1

:: 2. 删除 .md 扩展名关联
reg delete "HKCU\Software\Classes\SystemFileAssociations\.md\shell\MermaidStudio" /f >nul 2>&1

:: 3. 删除 .mmd 扩展名关联
reg delete "HKCU\Software\Classes\SystemFileAssociations\.mmd\shell\MermaidStudio" /f >nul 2>&1

echo [成功] 右键关联菜单已全部安全清除。
echo.
pause
