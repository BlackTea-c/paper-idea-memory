@echo off
setlocal

cd /d "%~dp0"

if not exist ".venv" (
  echo Creating venv...
  python -m venv .venv
)

call .venv\Scripts\activate

echo Installing requirements...
pip install -q -r requirements.txt

if "%PORT%"=="" set PORT=3200
if "%HOST%"=="" set HOST=127.0.0.1

echo.
echo ==============================================================
echo  Paper . Idea . Memory starting
echo ==============================================================
echo    Local:  http://127.0.0.1:%PORT%
echo    Config: config.example.yaml  (copy to config.yaml to override)
echo ==============================================================
echo.

python server.py

endlocal
