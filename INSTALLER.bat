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
python -c "import sys; print('Python', sys.version); sys.exit(not sys.version_info >= (3, 11))"
if errorlevel 1 (
    echo ECHEC : Python 3.11 ou plus recent est necessaire.
    goto :fail
)
python -c "import tkinter; print('Tkinter disponible')"
if errorlevel 1 (
    echo ECHEC : Tkinter est absent. Reparez Python en incluant Tcl/Tk et IDLE.
    goto :fail
)
if not exist "MediaLoader.pyw" (
    echo ECHEC : MediaLoader.pyw est introuvable a cote de cet installateur.
    goto :fail
)
if not exist ".venv\Scripts\python.exe" (
    echo Creation de l'environnement local .venv...
    python -m venv ".venv"
    if errorlevel 1 (
        echo ECHEC : creation de .venv impossible. Verifiez les permissions et Python.
        goto :fail
    )
)
set "APP_PYTHON=%~dp0.venv\Scripts\python.exe"
"%APP_PYTHON%" -c "import sys, tkinter; print('Python local :', sys.executable); sys.exit(not sys.version_info >= (3, 11))"
if errorlevel 1 (
    echo ECHEC : environnement local inutilisable ou Python trop ancien.
    echo Verifiez .venv et relancez l'installation.
    goto :fail
)
"%APP_PYTHON%" -m pip --version >nul 2>&1
if errorlevel 1 (
    echo ECHEC : pip est absent de l'environnement local.
    goto :fail
)
echo.
echo Installation locale de yt-dlp et FFmpeg, connexion Internet necessaire...
"%APP_PYTHON%" -m pip install -U "yt-dlp[default,deno,curl-cffi]" "imageio-ffmpeg"
if errorlevel 1 (
    echo ECHEC : installation des dependances impossible. Verifiez les messages ci-dessus.
    goto :fail
)
"%APP_PYTHON%" -c "import yt_dlp, curl_cffi; from yt_dlp.utils import DownloadCancelled; import media_config, media_destination, media_downloader, media_engine, media_jobs, media_log, media_options, media_selections, media_tools, media_urls; print('Dependances Python verifiees')"
if errorlevel 1 (
    echo ECHEC : dependances ou fichiers du programme manquants.
    echo Assurez-vous que tous les fichiers du depot sont dans le meme dossier.
    goto :fail
)
"%APP_PYTHON%" -c "import sys, imageio_ffmpeg; from media_tools import check_ffmpeg; p=imageio_ffmpeg.get_ffmpeg_exe(); ok, msg=check_ffmpeg(p); print('FFmpeg local :', p if ok else msg); sys.exit(0 if ok else 1)"
if errorlevel 1 (
    echo ECHEC : FFmpeg local introuvable ou inutilisable.
    goto :fail
)
echo.
echo INSTALLATION REUSSIE dans .venv.
echo Lancez LANCER.bat pour ouvrir BoitierMediaLoader.
if not "%NON_INTERACTIVE%"=="1" pause
exit /b 0

:fail
echo.
echo Installation non terminee. Conservez cette fenetre pour le diagnostic.
if not "%NON_INTERACTIVE%"=="1" pause
exit /b 1
