"""Préparation et vérification non destructive du dossier de téléchargement."""
import os
from pathlib import Path
import tempfile


def prepare_destination(folder):
    """Crée si nécessaire et tente une écriture temporaire ; propage les erreurs."""
    if not folder or not folder.strip():
        raise ValueError('Choisissez un dossier de destination.')
    directory = Path(folder).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.boitier-verification-', dir=str(directory))
    try:
        os.close(fd)
    finally:
        os.unlink(name)
    return str(directory)
