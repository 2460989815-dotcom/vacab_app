@echo off
chcp 65001 >nul
title VACB 背单词
cd /d "%~dp0"

echo ================================================
echo            VACB 背单词 - 一键启动
echo ================================================
echo.

echo  1. 激活 conda 环境 (3dgs)
call conda activate 3dgs
if errorlevel 1 (
    echo [警告] 无法激活 conda 环境 3dgs,改用系统 python 启动
)

echo [启动] python app.py ...
echo 浏览器将自动打开 http://localhost:5000
echo 关闭本窗口即停止服务
echo.
python app.py

pause
