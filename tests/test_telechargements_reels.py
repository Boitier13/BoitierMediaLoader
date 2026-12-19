"""Essais réseau facultatifs : courts extraits de publications publiques.

Seul BOITIER_TEST_TELECHARGEMENT=1 les active. Le travail est temporaire ; aucun
fichier ni cookie ne quitte le runner autrement que vers la plateforme source.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

try:
    import yt_dlp
    from yt_dlp.utils import download_range_func
    from media_downloader import create_downloader
    from media_engine import build_ydl_options
except ImportError:
    yt_dlp = None


class QuietLogger:
    def debug(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


SITES = (
    ('Odysee', 'https://odysee.com/@Mantega:1/First-day-LBRY:1'),
    ('Telegram public', 'https://t.me/europa_press/613'),
)


def safe_detail(error):
    text = re.sub(r'\x1b\[[0-9;]*m', '', str(error)).strip()
    text = re.sub(r'https?://[^\s]+', '[adresse masquée]', text)
    return text.replace('\r', ' ').replace('\n', ' ')[:300]


def annotate(level, title, message):
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        print(f'::{level} title={title}::{message.replace("%", "%25")}', flush=True)


@unittest.skipUnless(os.environ.get('BOITIER_TEST_TELECHARGEMENT') == '1',
                     'Tests de téléchargement réel désactivés')
class LiveDownloadTests(unittest.TestCase):
    def test_short_public_audio_and_video(self):
        self.assertIsNotNone(yt_dlp, 'yt-dlp est requis')
        ffmpeg = shutil.which('ffmpeg')
        self.assertTrue(ffmpeg, 'FFmpeg est requis')
        for site, url in SITES:
            for kind in ('audio', 'video'):
                with self.subTest(site=site, kind=kind), tempfile.TemporaryDirectory() as folder:
                    params = dict(kind=kind, audio='mp3', kbps='128', height='720',
                                  allow_unknown_height=True, playlist=False, thumb=False,
                                  turbo=False, aria2c=None, cookies='Aucun', folder=folder,
                                  ffmpeg=ffmpeg)
                    opts = build_ydl_options(params, lambda _: None, lambda _: None, QuietLogger())
                    opts.update(download_ranges=download_range_func(None, [(0, 4)]),
                                retries=1, fragment_retries=1, extractor_retries=1,
                                socket_timeout=20, max_filesize=25 * 1024 * 1024)
                    title = f'{site} {kind}'
                    try:
                        with create_downloader(opts) as ydl:
                            code = ydl.download([url])
                        files = [p for p in Path(folder).iterdir() if p.is_file()]
                        if code or len(files) != 1:
                            raise AssertionError(f'Code {code}, {len(files)} fichier(s) final(aux)')
                        result = subprocess.run([ffmpeg, '-hide_banner', '-i', str(files[0])],
                                                capture_output=True, text=True, timeout=30)
                        if 'Audio:' not in result.stderr:
                            raise AssertionError('Piste audio introuvable')
                        if kind == 'video' and 'Video:' not in result.stderr:
                            raise AssertionError('Piste vidéo introuvable')
                        if kind == 'audio' and not re.search(r'Audio: mp3.*\b128 kb/s', result.stderr):
                            raise AssertionError('MP3 128 kb/s non confirmé')
                    except Exception as error:
                        reason = f'{type(error).__name__} : {safe_detail(error)}'
                        annotate('error', title, reason)
                        self.fail(reason)
                    annotate('notice', title, 'Court extrait téléchargé et pistes vérifiées')


if __name__ == '__main__':
    unittest.main()
