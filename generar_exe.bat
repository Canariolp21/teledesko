@echo off
cd /d "%~dp0"
rem Se instala la primera vez y cada vez que cambia requirements.txt.
fc requirements.txt .venv\instalado.txt >nul 2>nul && goto build
echo Preparando el entorno...
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto error
.venv\Scripts\python -m pip install -r requirements.txt || goto error
copy /y requirements.txt .venv\instalado.txt >nul
:build
.venv\Scripts\python -m pip install "pyinstaller>=6.16,<7" || goto error
.venv\Scripts\python -m PyInstaller --noconfirm --clean teledesko.spec || goto error
echo.
echo Listo: dist\Teledesko.exe
pause
exit /b
:error
echo.
echo No se pudo generar el .exe. Copia el texto de arriba para revisarlo.
echo Si Teledesko.exe esta abierto, cierralo y vuelve a intentarlo.
pause
exit /b 1
