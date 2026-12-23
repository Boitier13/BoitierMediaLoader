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


def validated_media_output(path, folder, expected_extension=None):
    """Valide un média existant dans sa destination, jamais un fichier temporaire."""
    if not isinstance(path, (str, os.PathLike)) or not folder:
        return None
    try:
        base = Path(folder).expanduser().resolve()
        file = Path(path).expanduser().resolve(strict=True)
        relative = file.relative_to(base)
        allowed = {'.mp3', '.mkv', '.mp4'}
        expected = '.' + expected_extension.lower().lstrip('.') if expected_extension else None
        if (not file.is_file() or file.suffix.lower() not in allowed
                or (expected and file.suffix.lower() != expected)
                or any(part.casefold() == '.boitier-temp' for part in relative.parts)):
            return None
        return str(file)
    except (OSError, ValueError, TypeError, RuntimeError):
        return None


def grouped_destination(folder, grouping, kind):
    """Sous-dossier fixe et facultatif, sans jamais dériver d'un titre ou d'une URL."""
    if not folder or not folder.strip():
        raise ValueError('Choisissez un dossier de destination.')
    if grouping == 'none':
        return str(Path(folder).expanduser())
    if grouping != 'type' or kind not in ('audio', 'video'):
        raise ValueError('Classement de destination invalide.')
    base = Path(folder).expanduser()
    target = base / ('Audio' if kind == 'audio' else 'Videos')
    try:
        # Évite qu'un sous-dossier existant redirige hors de la destination.
        target.resolve().relative_to(base.resolve())
    except (OSError, ValueError, RuntimeError) as error:
        raise ValueError('Le sous-dossier pointe hors de la destination choisie.') from error
    return str(target)
