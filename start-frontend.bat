@echo off
echo ========================================
echo   情绪感知学习伴侣系统 - 前端启动
echo   Frontend Server
echo ========================================
echo.

where node >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未找到 Node.js，请先安装 Node.js 18+
    echo 下载地址: https://nodejs.org/
    pause
    exit /b 1
)

echo [信息] Node.js 版本:
node --version
echo [信息] npm 版本:
npm --version
echo.

cd /d "%~dp0\frontend"

if not exist "node_modules" (
    echo [信息] 安装前端依赖...
    npm install
    if %errorlevel% neq 0 (
        echo [错误] 依赖安装失败
        pause
        exit /b 1
    )
)

echo.
echo ========================================
echo   启动前端开发服务器
echo   地址: http://localhost:3000
echo ========================================
echo.

echo [提示] 按 Ctrl+C 停止服务
echo.

npm run dev

pause
