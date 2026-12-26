@echo off
setlocal
cd /d "%~dp0"
set "R5_PY=C:\ProgramData\anaconda3"
set "PATH=%R5_PY%;%R5_PY%\Library\bin;%R5_PY%\Scripts;%PATH%"
set "PYTHONUTF8=1"
if not exist "%R5_PY%\pythonw.exe" goto :missing
if not exist "phase4\peer\viewer8.py" goto :missing
if not exist "phase4\peer\build\v5.cpio" goto :missing
if not exist "phase4\peer\out\qemu-r5-v8" goto :missing
if not exist "phase4\peer\out\sd-observer.so" goto :missing
if not exist "phase4\peer\out\qemu-r5-cp7" goto :missing
if not exist "phase4\peer\v7\_linux\unicorn\lib\libunicorn.so.2" goto :missing
if not exist "phase4\peer\out\sd8.cpio" goto :missing
if not exist "phase4\peer\out\pixels8.so" goto :missing
if not exist "phase4\peer\v8\_linux\PIL\Image.py" goto :missing
if /i "%~1"=="--list" (
    "%R5_PY%\python.exe" -B -X utf8 "phase4\peer\viewer8.py" --list
    exit /b
)
if /i "%~1"=="--check" (
    "%R5_PY%\python.exe" -B -X utf8 "phase4\peer\check-v8.py"
    exit /b
)
if /i "%~1"=="--menu-cn" (
    start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer8.py" --menu-cn
    exit /b
)
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer8.py"
exit /b
:missing
echo Missing A7R V v0.8 files. See R5_lab\README.md
pause
exit /b 1
