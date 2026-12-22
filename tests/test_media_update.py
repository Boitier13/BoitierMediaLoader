import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import media_update as update


class Response(io.BytesIO):
    pass


class UpdateChecks(unittest.TestCase):
    def setUp(self):
        self.data = b'installateur de test'
        self.name = 'BoitierMediaLoader-Installation-0.3.0-x64.exe'
        self.url = 'https://github.com/Boitier13/BoitierMediaLoader/releases/download/v0.3.0/'
        self.manifest = {'version': '0.3.0', 'file': self.name, 'size': len(self.data),
                         'sha256': hashlib.sha256(self.data).hexdigest()}
        self.release = {'tag_name': 'v0.3.0', 'draft': False, 'prerelease': False, 'assets': [
            {'name': 'latest.json', 'state': 'uploaded', 'browser_download_url': self.url + 'latest.json'},
            {'name': self.name, 'state': 'uploaded', 'browser_download_url': self.url + self.name,
             'size': len(self.data)}]}

    def opener(self, url):
        if url == update.RELEASE_API:
            return Response(json.dumps(self.release).encode())
        if url.endswith('latest.json'):
            return Response(json.dumps(self.manifest).encode())
        return Response(self.data)

    def test_release_and_verified_download(self):
        found = update.check_release('0.2.0', self.opener)
        self.assertEqual(found['version'], '0.3.0')
        progress = []
        with tempfile.TemporaryDirectory() as folder:
            path = update.download_update(found, folder, progress.append, self.opener)
            self.assertEqual(path.read_bytes(), self.data)
            self.assertEqual(progress[-1], 100)
        self.assertIsNone(update.check_release('0.3.0', self.opener))

    def test_incomplete_or_corrupted_installation_is_not_saved(self):
        found = update.check_release('0.2.0', self.opener)
        for contents in (b'wrong', b'x' * (len(self.data) + 1), b'x' * len(self.data)):
            with tempfile.TemporaryDirectory() as folder:
                with self.assertRaises(ValueError):
                    update.download_update(found, folder, opener=lambda _: Response(contents))
                self.assertEqual(list(Path(folder).iterdir()), [])

    def test_rejects_invalid_manifest_assets_and_untrusted_urls(self):
        self.manifest['file'] = '../virus.exe'
        with self.assertRaises(ValueError):
            update.check_release('0.2.0', self.opener)
        self.manifest['file'] = self.name
        self.release['assets'][1]['browser_download_url'] = 'https://evil.example/file.exe'
        with self.assertRaises(ValueError):
            update.check_release('0.2.0', self.opener)
        for url in ['http://github.com/x', 'https://github.com.evil.example/x', 'https://user@github.com/x']:
            with self.assertRaises(ValueError):
                update.github_url(url)

    def test_invalid_versions_and_prerelease(self):
        for version in ['1.0', 'v1.0.0', '01.2.3', '1.0.0-beta']:
            with self.assertRaises(ValueError):
                update.version_tuple(version)
        self.release['prerelease'] = True
        self.assertIsNone(update.check_release('0.2.0', self.opener))
