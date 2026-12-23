"""Validation minimale des adresses collées, sans accès réseau."""
import re
from urllib.parse import urlsplit


_SPLIT = re.compile(r'\s+')
_SCHEME = re.compile(r'^[a-zA-Z][a-zA-Z0-9+.-]*://')


def normalize_urls(text):
    """Accepte HTTP(S), ou un domaine avec chemin sans schéma (HTTPS par défaut)."""
    urls, ignored = [], []
    for token in _SPLIT.split(text.strip()):
        if not token:
            continue
        if _SCHEME.match(token):
            candidate = token
        elif '.' in token and '/' in token:
            candidate = 'https://' + token
        else:
            ignored.append(token)
            continue
        try:
            parsed = urlsplit(candidate)
            # L'accès au port détecte les ports non numériques ou hors limites.
            host, _ = parsed.hostname, parsed.port
            valid = (parsed.scheme.lower() in ('http', 'https') and bool(host)
                     and not any(ord(char) < 32 or ord(char) == 127 for char in token)
                     and not any(char in host for char in '\\<>"'))
        except ValueError:
            valid = False
        (urls if valid else ignored).append(candidate if valid else token)
    return urls, ignored


def is_rumble_url(url):
    """Reconnaît le domaine Rumble, sans inclure les domaines ressemblants ou publicitaires."""
    try:
        host = (urlsplit(url).hostname or '').lower().rstrip('.')
    except ValueError:
        return False
    return host == 'rumble.com' or host.endswith('.rumble.com')


def read_link_file(path):
    """Lit un fichier texte UTF-8 (BOM accepté) ou UTF-16 avec BOM, sans l'exécuter."""
    with open(path, 'rb') as stream:
        data = stream.read()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = data.decode('utf-16')
    else:
        text = data.decode('utf-8-sig')
    if '\x00' in text:
        raise ValueError('Le fichier ne semble pas être un fichier texte valide.')
    return text
