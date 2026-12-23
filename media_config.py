"""Lecture et écriture prudentes des réglages JSON."""
import json
import os
from pathlib import Path
import tempfile


def load_config(path):
    """Renvoie des valeurs par défaut si aucun fichier n'existe ; signale les erreurs."""
    try:
        content = Path(path).read_text(encoding='utf-8')
    except FileNotFoundError:
        return {}
    try:
        data = json.loads(content)
    except (ValueError, UnicodeError) as error:
        raise ValueError('Le fichier de réglages est invalide.') from error
    if not isinstance(data, dict):
        raise ValueError('Le fichier de réglages doit contenir un objet JSON.')
    return data


def save_config(path, data):
    """Remplace le fichier uniquement après écriture complète, dans le même dossier."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(data, indent=1, ensure_ascii=False)
    fd, temp_name = tempfile.mkstemp(prefix='.reglages-', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def config_path(app_dir, frozen=False, environ=None):
    """Sépare les réglages utilisateur des fichiers d'une installation Windows."""
    environ = os.environ if environ is None else environ
    if frozen and os.name == 'nt':
        base = Path(environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
        return base / 'BoitierMediaLoader' / 'reglages.json'
    return Path(app_dir) / 'reglages.json'
