"""Vérification des dépendances externes, sans lancement de commande via un shell."""
import os
import subprocess


def check_ffmpeg(path, timeout=5):
    """Renvoie (succès, diagnostic) après une invocation courte de FFmpeg."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        result = subprocess.run([str(path), '-version'], capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=timeout,
                                creationflags=flags, check=False)
    except subprocess.TimeoutExpired:
        return False, 'FFmpeg ne répond pas.'
    except OSError as error:
        return False, f'Impossible de lancer FFmpeg : {error}'
    output = (result.stdout or '') + '\n' + (result.stderr or '')
    if result.returncode != 0 or 'ffmpeg version' not in output.lower():
        return False, 'Le fichier sélectionné ne semble pas être un exécutable FFmpeg fonctionnel.'
    return True, ''


def bundled_ffmpeg():
    """Retourne le binaire imageio-ffmpeg local si disponible, sans téléchargement."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, OSError, RuntimeError):
        return None
