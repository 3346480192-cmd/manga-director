@echo off
setlocal
set "runtime=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%runtime%" goto codex
where.exe py.exe >nul 2>nul
if not errorlevel 1 goto launcher
where.exe python.exe >nul 2>nul
if not errorlevel 1 goto python
echo Python not found. See README.txt for manual installation.
set "rc=1"
goto done
:codex
"%runtime%" -B -X utf8 "%~dp0setup.py" install
goto finish
:launcher
py.exe -3 -B -X utf8 "%~dp0setup.py" install
goto finish
:python
python.exe -B -X utf8 "%~dp0setup.py" install
:finish
set "rc=%errorlevel%"
if not "%rc%"=="0" echo See README.txt for troubleshooting and manual installation.
:done
if /i not "%~1"=="--no-pause" pause
exit /b %rc%
