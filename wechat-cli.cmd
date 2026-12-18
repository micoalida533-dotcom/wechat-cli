@echo off
setlocal
if exist "%~dp0runtime\python.exe" (
  "%~dp0runtime\python.exe" -I -B "%~dp0wechat_cli.py" %*
) else if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" -I -B "%~dp0wechat_cli.py" %*
) else (
  python -I -B "%~dp0wechat_cli.py" %*
)
exit /b %errorlevel%
