@echo off
rem QMS 本地一键启动：PostgreSQL(5433) -> 后端(8033) -> 前端(5173) -> 打开浏览器
setlocal
set "QMS_HOME=%~dp0"
set "PG_HOME=C:\Users\zhicheng_xiong\pgsql16"
set "PG_DATA=C:\Users\zhicheng_xiong\pgdata16"
echo [1/4] 检查 PostgreSQL ...
"%PG_HOME%\bin\pg_ctl.exe" -D "%PG_DATA%" status >nul 2>&1
if errorlevel 1 (
  echo       未运行，启动中 ...
  "%PG_HOME%\bin\pg_ctl.exe" -D "%PG_DATA%" -l "%PG_DATA%\pg.log" start
  timeout /t 3 /nobreak >nul
) else (
  echo       已在运行
)
echo [2/4] 启动后端 8033 ...
start "QMS-Backend" cmd /k "cd /d %QMS_HOME% && .venv\Scripts\activate && python manage.py runserver 127.0.0.1:8033"
echo [3/4] 启动前端 5173 ...
start "QMS-Frontend" cmd /k "cd /d %QMS_HOME%frontend && dev-local.cmd"
echo [4/4] 等待就绪并打开浏览器 ...
timeout /t 14 /nobreak >nul
start "" http://127.0.0.1:5173
echo.
echo 地址 http://127.0.0.1:5173    账号 admin / Admin@123456
pause
endlocal