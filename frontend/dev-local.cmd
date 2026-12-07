@echo off
rem QMS 前端本地启动（双击运行）
rem 代理指向本机后端 8033；构建临时目录指到工程内，避免系统 TEMP 权限问题
setlocal
set "ROOT=%~dp0"
set "QMS_API_TARGET=http://127.0.0.1:8033"
if not exist "%ROOT%.tmpbuild" mkdir "%ROOT%.tmpbuild"
set "TEMP=%ROOT%.tmpbuild"
set "TMP=%ROOT%.tmpbuild"
set "LOG=%ROOT%.tmpbuild\dev.log"
cd /d "%ROOT%"
echo [QMS] 启动前端，日志：%LOG%
echo [QMS] 浏览器访问 http://127.0.0.1:5173
echo [QMS] 关闭本窗口即停止前端。
echo ==== %DATE% %TIME% ==== >> "%LOG%"
call npm run dev >> "%LOG%" 2>&1
echo [QMS] 前端已退出，日志：%LOG%
pause
endlocal