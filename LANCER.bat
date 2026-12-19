@echo off
setlocal
cd /d "%~dp0"
python MediaLoader.pyw
if errorlevel 1 (
    echo.
    echo Echec du lancement. Executez INSTALLER.bat et verifiez les messages ci-dessus.
    pause
    exit /b 1
)
exit /b 0
