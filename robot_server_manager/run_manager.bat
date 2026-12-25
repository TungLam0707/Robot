@echo off
setlocal
cd /d "%~dp0"

REM Uu tien Python 3.12 neu da co.
where pyw >nul 2>nul
if not errorlevel 1 (
    py -3.12 --version >nul 2>nul
    if not errorlevel 1 (
        start "" pyw -3.12 "%~dp0main.py"
        exit /b 0
    )
)

REM Neu chua co Python 3.12 nhung may da co Python/Tkinter khac,
REM mo Server Manager bang runtime do de Fix Now cai Python 3.12.
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw "%~dp0main.py"
    exit /b 0
)
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%~dp0main.py"
    exit /b 0
)

REM May sach chua co Python nao: bootstrap runtime toi thieu de mo GUI.
echo Chua tim thay Python. Dang tai va cai Python 3.12.10 + Python Launcher...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
 "$ErrorActionPreference='Stop'; $u='https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'; $f=Join-Path $env:TEMP 'python-3.12.10-amd64.exe'; Invoke-WebRequest -Uri $u -OutFile $f; $p=Start-Process -FilePath $f -ArgumentList '/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_pip=1 Include_tcltk=1 Include_test=0' -Wait -PassThru; if ($p.ExitCode -notin @(0,3010)) { exit $p.ExitCode }"
if errorlevel 1 (
    echo [LOI] Khong the cai Python 3.12.10. Hay kiem tra Internet va thu lai.
    pause
    exit /b 1
)

where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3.12 "%~dp0main.py"
    exit /b 0
)
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" (
    start "" "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" "%~dp0main.py"
    exit /b 0
)

echo [LOI] Da cai Python nhung khong tim thay pythonw/pyw.
pause
exit /b 1
