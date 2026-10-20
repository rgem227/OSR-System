@echo off
chcp 65001 >nul
title Strategy-Plan Server

:: 创建 VBS 脚本来最小化窗口
echo Set WshShell = CreateObject("WScript.Shell") > "%temp%\minimize.vbs"
echo WshShell.Run "cmd /c osms_start.bat", 0, False >> "%temp%\minimize.vbs"

:: 执行最小化脚本
start wscript.exe "%temp%\minimize.vbs"

:: 删除临时文件
timeout /t 2 /nobreak >nul
del "%temp%\minimize.vbs" >nul 2>&1
exit