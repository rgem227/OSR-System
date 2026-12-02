@echo off
chcp 65001 >nul
title 办公用品领用系统重启

rem 应用端口，可通过环境变量覆盖；app.py 会读取 APP_PORT 或 PORT
if "%APP_PORT%"=="" set "APP_PORT=5000"

echo 正在停止旧进程（端口 %APP_PORT%）...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":%APP_PORT%" ^| findstr LISTENING') do (
    taskkill /F /PID %%p >nul 2>&1
)

timeout /t 2 /nobreak >nul

echo 正在重新启动...
call "%~dp0osms_start_minimized-1.bat"

exit
