"""Recherche et téléchargement prudents des mises à jour GitHub publiques."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from app_version import VERSION

RELEASE_API = 'https://api.github.com/repos/Boitier13/BoitierMediaLoader/releases/latest'
MAX_MANIFEST = 64 * 1024
MAX_INSTALLER = 300 * 1024 * 1024
_ALLOWED_HOSTS = {'api.github.com', 'github.com', 'objects.githubusercontent.com',
                  'release-assets.githubusercontent.com'}
_VERSION = re.compile(r'^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$')
_HASH = re.compile(r'^[0-9a-f]{64}$')


def version_tuple(value):
    match = _VERSION.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError('Numéro de version invalide')
    return tuple(map(int, match.groups()))


def github_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in _ALLOWED_HOSTS or parts.username or parts.password or parts.port not in (None, 443):
        raise ValueError('Adresse de mise à jour non autorisée')
    return url


def _open(url):
    # Vérifie chaque redirection, avant tout transfert vers la cible.
    from urllib.request import HTTPRedirectHandler, build_opener
    class SafeRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return super().redirect_request(req, fp, code, msg, headers, github_url(newurl))
    return build_opener(SafeRedirect()).open(Request(github_url(url), headers={
        'User-Agent': 'BoitierMediaLoader-Updater', 'Accept': 'application/vnd.github+json'}), timeout=30)


def read_json(url, opener=_open):
    with opener(github_url(url)) as response:
        data = response.read(MAX_MANIFEST + 1)
    if len(data) > MAX_MANIFEST:
        raise ValueError('Métadonnées trop volumineuses')
    result = json.loads(data.decode('utf-8'))
    if not isinstance(result, dict):
        raise ValueError('Métadonnées invalides')
    return result


def check_release(current=VERSION, opener=_open):
    release = read_json(RELEASE_API, opener)
    if release.get('draft') or release.get('prerelease'):
        return None
    tag = release.get('tag_name', '')
    version = tag[1:] if tag.startswith('v') else ''
    if version_tuple(version) <= version_tuple(current):
        return None
    assets = release.get('assets')
    if not isinstance(assets, list):
        raise ValueError('Fichiers de publication manquants')
    manifest = [a for a in assets if a.get('name') == 'latest.json' and a.get('state') == 'uploaded']
    if len(manifest) != 1:
        raise ValueError('Manifeste de mise à jour manquant')
    metadata = read_json(manifest[0].get('browser_download_url', ''), opener)
    name = f'BoitierMediaLoader-Installation-{version}-x64.exe'
    digest, size = metadata.get('sha256'), metadata.get('size')
    if (metadata.get('version') != version or metadata.get('file') != name
            or not isinstance(digest, str) or not _HASH.fullmatch(digest)
            or type(size) is not int or not 0 < size <= MAX_INSTALLER):
        raise ValueError('Manifeste de mise à jour invalide')
    installers = [a for a in assets if a.get('name') == name and a.get('state') == 'uploaded']
    if len(installers) != 1 or installers[0].get('size') != size:
        raise ValueError('Installateur de mise à jour absent ou incomplet')
    return {'version': version, 'sha256': digest, 'size': size,
            'url': github_url(installers[0].get('browser_download_url', '')), 'file': name}


def download_update(update, directory, progress=lambda _: None, opener=_open):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='telechargement-', suffix='.tmp', dir=directory)
    total = 0
    digest = hashlib.sha256()
    try:
        with os.fdopen(fd, 'wb') as output, opener(github_url(update['url'])) as response:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                total += len(chunk)
                if total > update['size']:
                    raise ValueError('Installateur trop volumineux')
                output.write(chunk)
                digest.update(chunk)
                progress(total * 100 // update['size'])
            output.flush()
            os.fsync(output.fileno())
        if total != update['size'] or digest.hexdigest() != update['sha256']:
            raise ValueError('Installateur incomplet ou corrompu')
        target = directory / update['file']
        os.replace(temporary, target)
        return target
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
