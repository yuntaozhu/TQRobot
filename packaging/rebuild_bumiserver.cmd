@echo off
setlocal
cd /d "%~dp0.."
echo ROOT=%CD%
set "BUMI_PY=D:\Anaconda\envs\bumi\python.exe"
if not exist "%BUMI_PY%" (
  echo FAIL: missing %BUMI_PY%
  exit /b 1
)
"%BUMI_PY%" -c "import PyInstaller; print('PyInstaller', PyInstaller.__version__)"
if errorlevel 1 (
  echo FAIL: PyInstaller missing in bumi env
  exit /b 1
)
echo Building BumiServer into dist-autoip ...
"%BUMI_PY%" -m PyInstaller packaging\BumiServer.spec --noconfirm --distpath dist-autoip --workpath build\pyi-bumi
if errorlevel 1 (
  echo FAIL: pyinstaller
  exit /b 1
)
if not exist "dist-autoip\BumiServer\BumiServer.exe" (
  echo FAIL: missing dist-autoip\BumiServer\BumiServer.exe
  exit /b 1
)
findstr /C:"/api/jog" "scripts\bumi_server.py" >nul
if errorlevel 1 (
  echo FAIL: source missing /api/jog
  exit /b 1
)
echo OK: dist-autoip\BumiServer ready
dir dist-autoip\BumiServer\BumiServer.exe
exit /b 0
