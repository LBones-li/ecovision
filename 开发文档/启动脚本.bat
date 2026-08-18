@echo off
chcp 65001 >nul
REM ============================================================
REM  智能垃圾分类识别系统 · 启动脚本
REM  架构：React 前端（5173）+ FastAPI 后端（8000，单 worker）
REM  环境搭建见 开发文档/环境搭建.md
REM ============================================================

REM 推理层 conda 环境 python 路径（按本机 conda env list 调整）
set PY=D:\Anaconda\envs\waste-yolo-gpu\python.exe

echo [1/2] 启动 FastAPI 后端（localhost:8000）...
start "waste-backend" cmd /k "cd /d %~dp0backend && %PY% -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 1 --reload"

echo [2/2] 启动 React 前端（localhost:5173）...
start "waste-frontend" cmd /k "cd /d %~dp0frontend\web && npm run dev"

echo 后端 API 文档 http://localhost:8000/docs ；前端 http://localhost:5173
pause
