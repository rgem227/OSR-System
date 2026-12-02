@echo off
chcp 65001 >nul
title 办公用品领用系统

rem 创建 VBS 脚本，使启动窗口最小化
echo Set WshShell = CreateObject("WScript.Shell") > "%temp%\osms_minimize.vbs"
echo WshShell.Run "cmd /c ""%~dp0osms_start.bat""", 0, False >> "%temp%\osms_minimize.vbs"

rem 执行最小化脚本
start wscript.exe "%temp%\osms_minimize.vbs"

rem 删除临时文件
timeout /t 2 /nobreak >nul
del "%temp%\osms_minimize.vbs" >nul 2>&1
exit
