"""Diagnostic facultatif : comparer les clients yt-dlp sur un lien Rumble public.

Le test ne télécharge pas les médias et n'utilise pas les cookies personnels.
"""
import os
import re
import unittest

try:
    import yt_dlp
    from yt_dlp.networking.impersonate import ImpersonateTarget
except ImportError:
    yt_dlp = None


class QuietLogger:
    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def report(level, profile, message):
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        message = message.replace('%', '%25').replace('\r', ' ').replace('\n', ' ')
        print(f'::{level} title=Rumble {profile}::{message}', flush=True)


@unittest.skipUnless(os.environ.get('BOITIER_TEST_RUMBLE') == '1', 'Diagnostic Rumble désactivé')
class RumbleDiagnosticTests(unittest.TestCase):
    def test_profiles(self):
        self.assertIsNotNone(yt_dlp, 'yt-dlp est nécessaire')
        # Publication publique issue de la suite de tests du projet yt-dlp.
        url = 'https://rumble.com/vdmum1-moose-the-dog-helps-girls-dig-a-snow-fort.html'
        for profile in ('normal', 'chrome', 'firefox'):
            with self.subTest(profile=profile):
                opts = {'quiet': True, 'no_warnings': True, 'noplaylist': True,
                        'socket_timeout': 20, 'extractor_retries': 1, 'retries': 1,
                        'logger': QuietLogger()}
                if profile != 'normal':
                    opts['impersonate'] = ImpersonateTarget(client=profile)
                try:
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=False)
                    if not info or not info.get('id'):
                        raise RuntimeError('Métadonnées absentes')
                except Exception as error:
                    detail = re.sub(r'https?://[^\s]+', '[adresse masquée]', str(error))
                    detail = re.sub(r'\x1b\[[0-9;]*m', '', detail).replace('\n', ' ')[:300]
                    reason = f'{type(error).__name__}: {detail}'
                    report('error', profile, reason)
                    self.fail(reason)
                report('notice', profile, 'Métadonnées récupérées')


if __name__ == '__main__':
    unittest.main()
