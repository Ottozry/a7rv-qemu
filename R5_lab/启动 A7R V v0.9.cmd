@echo off
setlocal
cd /d "%~dp0"
set "R5_PY=C:\ProgramData\anaconda3"
set "PATH=%R5_PY%;%R5_PY%\Library\bin;%R5_PY%\Scripts;%PATH%"
set "PYTHONUTF8=1"
if not exist "%R5_PY%\python.exe" goto :missing
"%R5_PY%\python.exe" -B -X utf8 "phase4\peer\v9c\launch.py" %*
if not errorlevel 1 exit /b 0
if "%~1"=="" pause
exit /b 1
:missing
echo Missing C:\ProgramData\anaconda3\python.exe
if "%~1"=="" pause
exit /b 2
