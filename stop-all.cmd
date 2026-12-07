@echo off
rem QMS 本地一键停止：停 5173、8033 上的进程，并停止 PostgreSQL
setlocal
set "PG_HOME=C:\Users\zhicheng_xiong\pgsql16"
set "PG_DATA=C:\Users\zhicheng_xiong\pgdata16"
echo [1/3] 停止前端 5173 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /r /c:"TCP.*:5173 .*LISTENING"') do taskkill /PID %%a /T /F >nul 2>&1
echo [2/3] 停止后端 8033 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr /r /c:"TCP.*:8033 .*LISTENING"') do taskkill /PID %%a /T /F >nul 2>&1
echo [3/3] 停止 PostgreSQL ...
"%PG_HOME%\bin\pg_ctl.exe" -D "%PG_DATA%" stop -m fast 2>nul
if errorlevel 1 (echo       未在运行) else (echo       已停止)
echo 完成。
pause
endlocal