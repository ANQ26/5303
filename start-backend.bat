@echo off
echo ========================================
echo   情绪感知学习伴侣系统 - 启动脚本
echo   Emotion-Aware Learning Companion
echo ========================================
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Python，请先安装 Python 3.10+
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [信息] Python 版本:
python --version
echo.

cd /d "%~dp0"

if not exist "backend\venv" (
    echo [信息] 创建虚拟环境...
    python -m venv backend\venv
    if %errorlevel% neq 0 (
        echo [错误] 创建虚拟环境失败
        pause
        exit /b 1
    )
    echo [信息] 虚拟环境创建成功
)

echo [信息] 激活虚拟环境...
call backend\venv\Scripts\activate.bat

echo [信息] 检查依赖...
pip show fastapi >nul 2>&1
if %errorlevel% neq 0 (
    echo [信息] 安装后端依赖...
    pip install -r backend\requirements.txt
    if %errorlevel% neq 0 (
        echo [警告] 部分依赖安装可能失败，请手动检查
    )
)

echo [信息] 创建必要的目录...
if not exist "data" mkdir data
if not exist "data\chroma" mkdir data\chroma
if not exist "data\knowledge" mkdir data\knowledge

echo.
echo ========================================
echo   启动后端服务
echo   地址: http://localhost:8000
echo   API文档: http://localhost:8000/docs
echo ========================================
echo.

echo [提示] 按 Ctrl+C 停止服务
echo.

python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload

pause
