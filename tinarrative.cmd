@echo off
setlocal
set "PYTHON="
set "MAKEFLAGS="
set "PYTHONUTF8=1"
set "PYTHONPATH=%~dp0src"
make -s -C "%~dp0." env 1>&2
if errorlevel 1 exit /b %errorlevel%
"%~dp0.venv\Scripts\python.exe" -m tinarrative %*
exit /b %errorlevel%
