@echo off
chcp 65001 >nul
title 办公用品领用系统重启

set "APP_PORT=9012"

echo 正在停止旧进程...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":%APP_PORT%" ^| findstr LISTENING') do (
    taskkill /F /PID %%p >nul 2>&1
)

timeout /t 2 /nobreak >nul

echo 正在重新启动...
call "%~dp0osms_start_minimized-1.bat"

exit
