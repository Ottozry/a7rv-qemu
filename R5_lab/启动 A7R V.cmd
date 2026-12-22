@echo off
setlocal
cd /d "%~dp0"
set "R5_PY=C:\ProgramData\anaconda3"
if not exist "%R5_PY%\pythonw.exe" goto :python_missing
set "PATH=%R5_PY%;%R5_PY%\Library\bin;%R5_PY%\Scripts;%PATH%"
set "PYTHONUTF8=1"
if not exist "phase4\peer\viewer.py" goto :files_missing
if /i "%~1"=="--basic" goto :basic
if /i "%~1"=="--dial" goto :dial
if /i "%~1"=="--full" goto :full
if /i "%~1"=="--station" goto :station
if /i "%~1"=="--body" goto :body
if /i "%~1"=="--os" goto :os
if /i "%~1"=="--firmware" goto :firmware
if /i "%~1"=="--check" (
    "%R5_PY%\python.exe" -B -X utf8 "phase4\peer\check-install.py"
    exit /b
)
if not exist "phase4\peer\build\dualboard.cpio" goto :files_missing
if not exist "phase4\peer\build\dualrecall.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-link" goto :files_missing
if /i "%~1"=="--test-restart" (
    "%R5_PY%\python.exe" -B -X utf8 "phase4\peer\test-restart.py" --bus
    exit /b
)
if /i "%~1"=="--menu-cn" (
    start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --bus --menu-cn
    exit /b
)
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --bus
exit /b
:os
if not exist "phase4\peer\build\os400.cpio" goto :files_missing
if not exist "phase4\peer\build\osmemory.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-ports" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --os
exit /b
:firmware
if not exist "phase4\peer\build\volumes.cpio" goto :files_missing
if not exist "phase4\peer\build\volmemory.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-ports" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --firmware
exit /b
:body
if not exist "phase4\peer\build\body.cpio" goto :files_missing
if not exist "phase4\peer\build\memory.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-body" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --body
exit /b
:station
if not exist "phase4\peer\build\station.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-station" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --system
exit /b
:full
if not exist "phase4\peer\build\full.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-dial" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --full
exit /b
:dial
if not exist "phase4\peer\build\dial.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-dial" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --dial
exit /b
:basic
if not exist "phase4\peer\build\screen.cpio" goto :files_missing
if not exist "phase4\peer\out\qemu-r5-desktop" goto :files_missing
start "" "%R5_PY%\pythonw.exe" -B -X utf8 "%~dp0phase4\peer\viewer.py" --basic
exit /b
:python_missing
echo Windows Anaconda Python is missing. See phase4\peer\README.md
pause
exit /b 1
:files_missing
echo The VM files are missing. See phase4\peer\README.md
pause
exit /b 1
