@echo off
setlocal
cd /d "%~dp0\.."
echo Building BumiServer.exe with conda env bumi ...
call conda run -n bumi python -m pip install -q pyinstaller flask
call conda run -n bumi pyinstaller --noconfirm --clean packaging\BumiServer.spec
echo.
echo Done. Copy the whole folder:
echo   dist\BumiServer\
echo Double-click:
echo   dist\BumiServer\BumiServer.exe
echo Service:
echo   http://127.0.0.1:9550
endlocal
