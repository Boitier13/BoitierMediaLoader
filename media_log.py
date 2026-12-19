"""Messages de diagnostic : réduction des données sensibles et taille bornée."""
import re

MAX_LOG_CHARS = 100_000
TRUNCATED = '[Début du journal supprimé : limite de taille atteinte]\n'
# Masquer l'URL entière : certains services placent aussi des jetons dans le chemin.
_URL = re.compile(r'https?://[^\s<>"\']+', re.IGNORECASE)
_HEADER = re.compile(r'(?i)\b(authorization|proxy-authorization|cookie|set-cookie)\s*:\s*[^\r\n]*')
_SECRET = re.compile(
    r'(?i)\b(authorization|proxy-authorization|cookie|set-cookie|password|passwd|'
    r'access_token|refresh_token|api[_-]?key|token)\s*[:=]\s*[^\s,;]+')


def redact_log(text):
    """Masquage prudent mais non exhaustif ; vérifier avant tout partage."""
    text = _URL.sub('[lien masqué]', str(text))
    text = _HEADER.sub(lambda match: match.group(1) + ': [masqué]', text)
    return _SECRET.sub(lambda match: match.group(1) + '=[masqué]', text)


def append_bounded_log(previous, entry, limit=MAX_LOG_CHARS):
    """Conserve la fin du journal avec un avertissement si celui-ci est tronqué."""
    combined = previous + entry
    if len(combined) <= limit:
        return combined
    if limit <= len(TRUNCATED):
        return TRUNCATED[:limit]
    tail = combined[-(limit - len(TRUNCATED)):]
    # La coupe ne doit pas commencer au milieu d'une ligne quand c'est possible.
    if 0 <= tail.find('\n') < len(tail) - 1:
        tail = tail.split('\n', 1)[1]
    return TRUNCATED + tail
