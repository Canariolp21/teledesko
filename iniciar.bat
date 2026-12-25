@echo off
cd /d "%~dp0"
rem Se instala la primera vez y cada vez que cambia requirements.txt.
fc requirements.txt .venv\instalado.txt >nul 2>nul && goto run
echo Preparando Teledesko. Puede tardar unos minutos...
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto error
.venv\Scripts\python -m pip install -r requirements.txt || goto error
copy /y requirements.txt .venv\instalado.txt >nul
:run
.venv\Scripts\python main.py %*
if errorlevel 1 pause
exit /b
:error
echo.
echo No se pudo preparar. Comprueba que tienes Python 3.12 o posterior (python.org) e internet.
pause
