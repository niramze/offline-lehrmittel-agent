@echo off
setlocal
set ROOT=%~dp0
set PYTHONHOME=%ROOT%runtime\python
set PYTHONPATH=%ROOT%vendor
"%ROOT%runtime\python\python.exe" -c "import sys; sys.path.insert(0, r'%ROOT%'); from app_core import load_config, setup_logging, DatabaseManager; config=load_config(); logger=setup_logging(); db=DatabaseManager(config, logger); print(db.refresh_all())"
