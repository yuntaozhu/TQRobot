@echo off
setlocal
cd /d "%~dp0\.."
echo Building BumiServer.exe with conda env bumi ...
call conda run -n bumi python -m pip install -q pyinstaller flask
call conda run -n bumi pyinstaller --noconfirm --clean packaging\BumiServer.spec
if errorlevel 1 (
  echo PyInstaller FAILED
  exit /b 1
)
echo.
echo Syncing to dist-autoip\BumiServer for tanqiBot pack ...
if exist dist-autoip\BumiServer rmdir /s /q dist-autoip\BumiServer
mkdir dist-autoip 2>nul
xcopy /e /i /y dist\BumiServer dist-autoip\BumiServer
echo.
echo Done.
echo   dist\BumiServer\BumiServer.exe
echo   dist-autoip\BumiServer\  ^(tanqiBot extraResources^)
echo Service after launch:
echo   http://127.0.0.1:9550/teach
endlocal
