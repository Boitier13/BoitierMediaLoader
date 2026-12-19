@echo off
setlocal
set "NON_INTERACTIVE=0"
if /i "%~1"=="--non-interactive" set "NON_INTERACTIVE=1"
cd /d "%~dp0"
title Installation de BoitierMediaLoader

echo Installation / mise a jour de BoitierMediaLoader
echo.
where python >nul 2>&1
if errorlevel 1 (
    echo ECHEC : Python est introuvable dans le PATH.
    echo Installez Python 3.11 ou plus recent avec pip et Tcl/Tk, puis relancez ce fichier.
    goto :fail
)
python -c "import sys; print('Python', sys.version); sys.exit(sys.version_info < (3, 11))"
if errorlevel 1 (
    echo ECHEC : Python 3.11 ou plus recent est necessaire.
    goto :fail
)
python -c "import tkinter; print('Tkinter disponible')"
if errorlevel 1 (
    echo ECHEC : Tkinter est absent. Reparez Python en incluant Tcl/Tk et IDLE.
    goto :fail
)
python -m pip --version >nul 2>&1
if errorlevel 1 (
    echo ECHEC : pip est absent. Reparez votre installation de Python avec pip.
    goto :fail
)
if not exist "MediaLoader.pyw" (
    echo ECHEC : MediaLoader.pyw est introuvable a cote de cet installateur.
    goto :fail
)
echo.
echo Installation de yt-dlp et de ses dependances, connexion Internet necessaire...
python -m pip install -U "yt-dlp[default,deno,curl-cffi]"
if errorlevel 1 (
    echo ECHEC : installation de yt-dlp impossible. Verifiez les messages ci-dessus.
    goto :fail
)
python -c "import yt_dlp, curl_cffi; from yt_dlp.utils import DownloadCancelled; import media_config, media_destination, media_downloader, media_engine, media_jobs, media_log, media_selections, media_tools, media_urls; print('Dependances Python verifiees')"
if errorlevel 1 (
    echo ECHEC : dependances ou fichiers du programme manquants.
    echo Assurez-vous que tous les fichiers du depot sont dans le meme dossier.
    goto :fail
)
echo.
echo INSTALLATION REUSSIE.
echo Placez ffmpeg.exe et ffprobe.exe dans ce dossier ou dans le PATH.
echo Pour utiliser le meme Python que cet installateur, lancez LANCER.bat.
if not "%NON_INTERACTIVE%"=="1" pause
exit /b 0

:fail
echo.
echo Installation non terminee. Conservez cette fenetre pour le diagnostic.
if not "%NON_INTERACTIVE%"=="1" pause
exit /b 1
