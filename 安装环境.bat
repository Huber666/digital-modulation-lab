@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo 安装完成，请运行 启动实验室.bat
pause
exit /b 0
:failed
echo 安装失败，请检查 Python 和网络后重新运行。
pause
exit /b 1
