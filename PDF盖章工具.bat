@echo off
set "PYTHONW=C:\Users\veryr\.workbuddy\binaries\python\envs\pdf_stamp\Scripts\pythonw.exe"
set "PYTHON=C:\Users\veryr\.workbuddy\binaries\python\envs\pdf_stamp\Scripts\python.exe"
set "SCRIPT=%~dp0pdf_stamp_tool.py"

if not exist "%SCRIPT%" (
    echo [错误] 找不到程序文件: %SCRIPT%
    pause
    exit /b 1
)

if exist "%PYTHONW%" (
    start "" "%PYTHONW%" "%SCRIPT%"
) else if exist "%PYTHON%" (
    start "" "%PYTHON%" "%SCRIPT%"
) else (
    echo [错误] 找不到 Python 解释器
    pause
    exit /b 1
)
