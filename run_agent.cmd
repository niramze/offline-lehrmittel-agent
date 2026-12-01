@echo off
setlocal
set ROOT=%~dp0
set PYTHONHOME=%ROOT%runtime\python
set PYTHONPATH=%ROOT%vendor
"%ROOT%runtime\python\python.exe" "%ROOT%desktop_app.py"
