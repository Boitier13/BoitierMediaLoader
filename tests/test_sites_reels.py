"""Tests réseau facultatifs : lancés uniquement avec BOITIER_TEST_SITES=1.

Ils vérifient l'analyse de publications publiques connues, sans télécharger les
médias. Un échec peut venir du site, du réseau, d'une limitation ou de yt-dlp.
"""
import os
import re
import unittest

try:
    import yt_dlp
except ImportError:
    yt_dlp = None


class QuietLogger:
    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


# Exemples publics issus des tests de yt-dlp. Aucun identifiant utilisateur.
CASES = (
    ('YouTube', 'https://www.youtube.com/watch?v=YE7VzlLtp-4'),
    ('Odysee', 'https://odysee.com/@Mantega:1/First-day-LBRY:1'),
    ('Rumble', 'https://rumble.com/vdmum1-moose-the-dog-helps-girls-dig-a-snow-fort.html'),
    ('Telegram public', 'https://t.me/europa_press/613'),
)


@unittest.skipUnless(os.environ.get('BOITIER_TEST_SITES') == '1',
                     'Essais réseau désactivés : BOITIER_TEST_SITES=1 pour les activer')
class LiveSitesTests(unittest.TestCase):
    def test_public_media_metadata(self):
        self.assertIsNotNone(yt_dlp, 'yt-dlp est nécessaire')
        for site, url in CASES:
            with self.subTest(site=site):
                options = {'quiet': True, 'no_warnings': True, 'skip_download': True,
                           'noplaylist': True, 'socket_timeout': 20, 'retries': 1,
                           'extractor_retries': 1, 'logger': QuietLogger()}
                try:
                    with yt_dlp.YoutubeDL(options) as ydl:
                        info = ydl.extract_info(url, download=False)
                except Exception as error:
                    detail = re.sub(r'\x1b\[[0-9;]*m', '', str(error)).strip()
                    # Ne pas exposer les URL ni permettre d'injecter une commande Actions.
                    detail = re.sub(r'https?://[^\s]+', '[adresse masquée]', detail)
                    detail = detail.replace('\r', ' ').replace('\n', ' ')[:300]
                    reason = f'analyse impossible ({type(error).__name__}) : {detail}'
                    if os.environ.get('GITHUB_ACTIONS') == 'true':
                        safe_reason = reason.replace('%', '%25')
                        print(f'::error title=Diagnostic {site}::{safe_reason}', flush=True)
                    self.fail(f'{site} : {reason}')
                if not info or not info.get('id') or not (info.get('formats') or info.get('url')):
                    if os.environ.get('GITHUB_ACTIONS') == 'true':
                        print(f'::error title=Diagnostic {site}::Aucun média exploitable détecté', flush=True)
                    self.fail(f'{site} : aucun média exploitable détecté')
                if os.environ.get('GITHUB_ACTIONS') == 'true':
                    print(f'::notice title=Diagnostic {site}::Métadonnées analysées', flush=True)


if __name__ == '__main__':
    unittest.main()
