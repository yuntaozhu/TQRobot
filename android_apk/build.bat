@echo off
setlocal enabledelayedexpansion
REM ═══════════════════════════════════════════════════════════════
REM  Bumi APK Builder
REM ═══════════════════════════════════════════════════════════════

set ANDROID_HOME=C:\Users\87729\Android
set BUILD_TOOLS=%ANDROID_HOME%\build-tools\35.0.0\android-15
set PLATFORM=%ANDROID_HOME%\platforms\android-35
set AAPT2=%BUILD_TOOLS%\aapt2.exe
set D8=%BUILD_TOOLS%\d8.bat
set ZIPALIGN=%BUILD_TOOLS%\zipalign.exe
set APKSIGNER=%BUILD_TOOLS%\apksigner.bat

set PROJECT_DIR=%~dp0
set APP_DIR=%PROJECT_DIR%app
set SRC=%APP_DIR%\src\main
set BUILD=%PROJECT_DIR%build
set RES=%SRC%\res
set JAVA_SRC=%SRC%\java

echo === Bumi APK Build ===
echo.

REM Clean
if exist "%BUILD%" rmdir /s /q "%BUILD%"
mkdir "%BUILD%" 2>nul
mkdir "%BUILD%\obj" 2>nul

REM 1. Compile resources
echo [1] Compiling resources...
"%AAPT2%" compile -o "%BUILD%\obj\res.zip" --dir "%RES%" 2>&1
if %errorlevel% neq 0 (echo FAILED & exit /b 1)
echo   OK

REM 2. Link resources into APK
echo [2] Linking APK...
"%AAPT2%" link -o "%BUILD%\bumi-unaligned.apk" ^
    -I "%PLATFORM%\android.jar" ^
    --manifest "%SRC%\AndroidManifest.xml" ^
    --java "%BUILD%\obj" ^
    --min-sdk-version 24 ^
    --target-sdk-version 35 ^
    --version-code 1 ^
    --version-name "1.0" ^
    -R "%BUILD%\obj\res.zip" ^
    --auto-add-overlay 2>&1
if %errorlevel% neq 0 (echo FAILED & exit /b 1)
echo   OK

REM 3. Compile Java
echo [3] Compiling Java...
dir /s /b "%JAVA_SRC%\*.java" > "%BUILD%\obj\sources.txt"
javac -source 1.8 -target 1.8 ^
    -bootclasspath "%PLATFORM%\android.jar" ^
    -d "%BUILD%\obj\classes" ^
    @%BUILD%\obj\sources.txt 2>&1
if %errorlevel% neq 0 (echo FAILED & exit /b 1)
echo   OK

REM 4. D8 -> classes.dex
echo [4] Converting to DEX...
call "%D8%" --lib "%PLATFORM%\android.jar" ^
    --output "%BUILD%\obj" ^
    "%BUILD%\obj\classes\com\bumi\app\*.class" 2>&1
if %errorlevel% neq 0 (echo FAILED & exit /b 1)
echo   OK

REM 5. Add classes.dex to APK
echo [5] Adding DEX to APK...
cd "%BUILD%\obj"
jar uf "%BUILD%\bumi-unaligned.apk" classes.dex 2>&1
cd "%PROJECT_DIR%"
echo   OK

REM 6. Zipalign
echo [6] Aligning...
"%ZIPALIGN%" -f 4 "%BUILD%\bumi-unaligned.apk" "%BUILD%\bumi-aligned.apk" 2>&1
if %errorlevel% neq 0 (echo FAILED & exit /b 1)
echo   OK

REM 7. Sign with debug key
echo [7] Signing...
if not exist "%PROJECT_DIR%debug.keystore" (
    keytool -genkey -v -keystore "%PROJECT_DIR%debug.keystore" ^
        -alias bumiapp -keyalg RSA -keysize 2048 -validity 10000 ^
        -storepass android -keypass android ^
        -dname "CN=Bumi, OU=Dev, O=Bumi, L=Beijing, ST=Beijing, C=CN" 2>&1
)

call "%APKSIGNER%" sign --ks "%PROJECT_DIR%debug.keystore" ^
    --ks-pass pass:android --key-pass pass:android ^
    --out "%PROJECT_DIR%bumi.apk" ^
    "%BUILD%\bumi-aligned.apk" 2>&1
if %errorlevel% neq 0 (echo FAILED & exit /b 1)
echo   OK

echo.
echo === BUILD COMPLETE ===
echo APK: %PROJECT_DIR%bumi.apk
dir "%PROJECT_DIR%bumi.apk" 2>nul