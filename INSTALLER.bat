@echo off
echo Installation / mise a jour de yt-dlp (connexion internet necessaire)...
python --version
python -m pip install -U "yt-dlp[default,deno]"
if errorlevel 1 (echo. & echo ECHEC : faites une capture de cette fenetre.) else (echo. & echo INSTALLATION REUSSIE. Double-cliquez maintenant sur MediaLoader.pyw)
pause
