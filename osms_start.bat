@echo off
chcp 65001 >nul
title 办公用品领用系统

rem 使用脚本所在目录，避免写死本机绝对路径
cd /d "%~dp0"

echo 当前路径: %cd%
echo 正在启动...

python app.py

pause
