import os
import threading
import unittest
from unittest.mock import patch

try:
    import yt_dlp
    from media_downloader import SafeYoutubeDL, create_downloader
    from yt_dlp.utils import DownloadCancelled
except ImportError:
    yt_dlp = None


@unittest.skipUnless(yt_dlp, 'yt-dlp non installé')
class SafeDownloaderTests(unittest.TestCase):
    def test_firefox_compatibility_only_for_rumble(self):
        from yt_dlp.networking.impersonate import ImpersonateTarget
        # Teste le constructeur réel et ses cibles, sans contacter le réseau.
        with yt_dlp.YoutubeDL({'quiet': True}) as probe:
            if not probe._impersonate_target_available(ImpersonateTarget(client='firefox')):
                if os.environ.get('BOITIER_REQUIRE_INTEGRATION') == '1':
                    self.fail('curl-cffi ou profil Firefox requis en CI')
                self.skipTest('curl-cffi ou profil Firefox indisponible')
        for url in ('https://rumble.com/v123', 'https://www.rumble.com/embed/x'):
            with self.subTest(url=url), create_downloader({'quiet': True}, url=url) as ydl:
                self.assertEqual(ydl.params['impersonate'], ImpersonateTarget(client='firefox'))
        for url in ('https://youtube.com/watch?v=123', 'https://d4.ads.rmbl.ws/c',
                    'https://rumble.com.example.org/x'):
            with self.subTest(url=url), create_downloader({'quiet': True}, url=url) as ydl:
                self.assertNotIn('impersonate', ydl.params)

    def test_same_media_is_serialized_and_waiter_can_be_cancelled(self):
        first_inside = threading.Event()
        release_first = threading.Event()
        second_started = threading.Event()
        cancel = threading.Event()
        calls = []
        errors = []
        info = {'extractor_key': 'Youtube', 'id': 'abc'}

        def fake_process(ydl, item):
            calls.append(item['id'])
            first_inside.set()
            if not release_first.wait(3):
                raise AssertionError('première tâche bloquée')

        first = SafeYoutubeDL({'quiet': True, 'paths': {'home': 'same'}})
        second = SafeYoutubeDL({'quiet': True, 'paths': {'home': 'same'}}, cancelled=cancel.is_set)

        def run_first():
            try:
                first.process_info(dict(info))
            except Exception as error:
                errors.append(error)

        def run_second():
            second_started.set()
            try:
                second.process_info(dict(info))
            except DownloadCancelled:
                errors.append('cancelled')

        with patch.object(yt_dlp.YoutubeDL, 'process_info', fake_process):
            a = threading.Thread(target=run_first)
            b = threading.Thread(target=run_second)
            a.start()
            try:
                self.assertTrue(first_inside.wait(2))
                b.start()
                self.assertTrue(second_started.wait(2))
                cancel.set()
                b.join(2)
                self.assertFalse(b.is_alive())
                self.assertEqual(calls, ['abc'])
                self.assertEqual(errors, ['cancelled'])
            finally:
                release_first.set()
                a.join(3)
                if b.is_alive():
                    b.join(3)
        self.assertFalse(a.is_alive())


if __name__ == '__main__':
    unittest.main()
