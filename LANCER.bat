@echo off
setlocal
cd /d "%~dp0"
set "APP_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%APP_PYTHON%" (
    echo Installation locale absente. Lancez d'abord INSTALLER.bat dans ce dossier.
    if /i not "%~1"=="--check" pause
    exit /b 1
)
if /i "%~1"=="--check" (
    "%APP_PYTHON%" -c "import sys, tkinter, yt_dlp, curl_cffi, imageio_ffmpeg; from media_tools import check_ffmpeg; p=imageio_ffmpeg.get_ffmpeg_exe(); ok, msg=check_ffmpeg(p); print('Python local :', sys.executable); print('FFmpeg :', p if ok else msg); sys.exit(0 if ok and sys.prefix != sys.base_prefix else 1)"
    if errorlevel 1 exit /b 1
    exit /b 0
)
"%APP_PYTHON%" MediaLoader.pyw
if errorlevel 1 (
    echo.
    echo Echec du lancement. Executez INSTALLER.bat et verifiez les messages ci-dessus.
    pause
    exit /b 1
)
exit /b 0
