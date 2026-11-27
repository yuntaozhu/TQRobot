@echo off
setlocal
cd /d "%~dp0\.."
echo Building BumiServer-High.exe with conda env bumi ...
call conda run -n bumi python -m pip install -q pyinstaller flask
call conda run -n bumi pyinstaller --noconfirm --clean packaging\BumiServer.spec --distpath dist-autoip --workpath build\pyi-bumi
if errorlevel 1 (
  echo PyInstaller FAILED
  exit /b 1
)
echo.
echo Done.
echo   dist-autoip\BumiServer-High\BumiServer-High.exe
echo   ^(tanqiBot extraResources^)
echo Service after launch:
echo   http://127.0.0.1:9550/teach
endlocal
