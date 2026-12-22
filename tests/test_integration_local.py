"""Tests de bout en bout hors Internet : yt-dlp + FFmpeg + serveur HTTP local."""
import functools
import hashlib
import http.server
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

from media_engine import build_ydl_options

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

FFMPEG = os.environ.get('BOITIER_TEST_FFMPEG') or shutil.which('ffmpeg')


class RequiredDependenciesTests(unittest.TestCase):
    def test_required_integration_dependencies(self):
        if os.environ.get('BOITIER_REQUIRE_INTEGRATION') == '1':
            self.assertIsNotNone(yt_dlp, 'yt-dlp est requis en CI')
            self.assertTrue(FFMPEG, 'FFmpeg est requis en CI')


class QuietLogger:
    def debug(self, message):
        pass

    def warning(self, message):
        pass

    def error(self, message):
        pass


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (BrokenPipeError, ConnectionResetError):
            pass


@unittest.skipUnless(yt_dlp and FFMPEG, 'yt-dlp et ffmpeg nécessaires aux tests d’intégration')
class LocalDownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.source = cls.root / 'source'
        cls.source.mkdir()
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:sample_rate=44100:duration=2',
                        '-c:a', 'pcm_s16le', str(cls.source / 'audio.wav')], check=True)
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                        '-i', 'color=c=blue:s=320x240:r=10:d=1', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:duration=1', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest',
                        str(cls.source / 'video.mp4')], check=True)
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i',
                        str(cls.source / 'video.mp4'), '-c', 'copy', '-an',
                        str(cls.source / 'video-only.mp4')], check=True)
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i',
                        str(cls.source / 'video.mp4'), '-c', 'copy', '-vn',
                        str(cls.source / 'audio-only.m4a')], check=True)
        handler = functools.partial(QuietHandler, directory=str(cls.source))
        cls.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.httpd.server_port}'
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i',
                        str(cls.source / 'audio.wav'), '-c:a', 'libmp3lame', '-b:a', '96k',
                        str(cls.source / 'original.mp3')], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()
        cls.tmp.cleanup()

    def opts(self, folder, **changes):
        data = dict(kind='audio', audio='mp3', kbps='96', height='480', playlist=False,
                    thumb=False, turbo=False, aria2c=None, cookies='Aucun',
                    folder=str(folder), ffmpeg=FFMPEG)
        data.update(changes)
        return build_ydl_options(data, lambda _: None, lambda _: None, None)

    def test_real_ffmpeg_dependency_check(self):
        from media_tools import check_ffmpeg
        self.assertEqual(check_ffmpeg(FFMPEG), (True, ''))
        self.assertFalse(check_ffmpeg(self.root / 'missing-ffmpeg')[0])

    def test_mp3_bitrates_are_encoded_by_ffmpeg(self):
        from media_downloader import create_downloader
        for bitrate in ('32', '48', '64', '96', '128', '160', '192', '256', '320'):
            with self.subTest(bitrate=bitrate):
                dest = self.root / f'mp3-{bitrate}'
                dest.mkdir()
                with create_downloader(self.opts(dest, kbps=bitrate)) as ydl:
                    self.assertEqual(ydl.download([self.url + '/audio.wav']), 0)
                files = list(dest.glob('*.mp3'))
                self.assertEqual(len(files), 1)
                # FFmpeg indique les caractéristiques même si l'appel sans sortie retourne une erreur.
                info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                      capture_output=True, text=True).stderr
                self.assertRegex(info, rf'Audio: mp3.*\b{bitrate} kb/s')

    def test_local_playlist_downloads_each_item_without_name_collision(self):
        from media_downloader import create_downloader
        dest = self.root / 'playlist'
        dest.mkdir()
        url = self.url + '/audio.wav'
        items = [
            {'id': f'item-{i}', 'title': 'Même titre', 'extractor': 'test',
             'extractor_key': 'Generic', 'webpage_url': url,
             'formats': [{'format_id': 'audio', 'url': url, 'ext': 'wav',
                          'vcodec': 'none', 'acodec': 'pcm_s16le'}]}
            for i in (1, 2)
        ]
        playlist = {'_type': 'playlist', 'id': 'list', 'title': 'Test playlist',
                    'extractor': 'test', 'extractor_key': 'Generic', 'entries': items}
        with create_downloader(self.opts(dest, kbps='128', playlist=True)) as ydl:
            ydl.process_ie_result(playlist, download=True)
            recorded = ydl.final_outputs[:]
        outputs = list(dest.rglob('*.mp3'))
        self.assertEqual(set(recorded), {str(path.resolve()) for path in outputs})
        self.assertEqual(len(outputs), 2)
        self.assertNotEqual(outputs[0].name, outputs[1].name)
        for output in outputs:
            info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(output)],
                                  capture_output=True, text=True).stderr
            self.assertRegex(info, r'Audio: mp3.*\b128 kb/s')

    def test_playlist_partial_error_is_reported_without_skipping_next_item(self):
        from media_downloader import create_downloader
        dest = self.root / 'playlist-partial-error'
        dest.mkdir()
        entries = []
        for name in ('absent.wav', 'audio.wav'):
            url = self.url + '/' + name
            entries.append({'id': name, 'title': name, 'extractor': 'test',
                            'extractor_key': 'Generic', 'webpage_url': url,
                            'formats': [{'format_id': 'audio', 'url': url, 'ext': 'wav',
                                         'vcodec': 'none', 'acodec': 'pcm_s16le'}]})
        playlist = {'_type': 'playlist', 'id': 'list', 'title': 'Playlist',
                    'extractor': 'test', 'extractor_key': 'Generic', 'entries': entries}
        opts = self.opts(dest, kbps='128', playlist=True)
        opts.update(retries=0, logger=QuietLogger())
        with create_downloader(opts) as ydl:
            ydl.process_ie_result(playlist, download=True)
            self.assertNotEqual(ydl._download_retcode, 0)
        outputs = list(dest.rglob('*.mp3'))
        self.assertEqual(len(outputs), 1)
        self.assertIn('audio.wav', outputs[0].name)

    def test_playlist_cancellation_does_not_start_following_item(self):
        from media_downloader import create_downloader
        from yt_dlp.utils import DownloadCancelled
        dest = self.root / 'cancel-playlist'
        dest.mkdir()
        events = []
        url = self.url + '/audio.wav'
        entries = [{'id': f'item-{i}', 'title': f'item-{i}', 'extractor': 'test',
                    'extractor_key': 'Generic', 'webpage_url': url,
                    'formats': [{'format_id': 'audio', 'url': url, 'ext': 'wav',
                                 'vcodec': 'none', 'acodec': 'pcm_s16le'}]}
                   for i in (1, 2)]
        playlist = {'_type': 'playlist', 'id': 'list', 'title': 'Playlist',
                    'extractor': 'test', 'extractor_key': 'Generic', 'entries': entries}
        opts = self.opts(dest, kbps='128', playlist=True)
        def cancel(event):
            if event['status'] == 'downloading':
                events.append(event['info_dict']['id'])
                raise DownloadCancelled()
        opts['progress_hooks'] = [cancel]
        with create_downloader(opts) as ydl:
            with self.assertRaises(DownloadCancelled):
                ydl.process_ie_result(playlist, download=True)
        self.assertEqual(events, ['item-1'])
        self.assertFalse(list(dest.rglob('*.mp3')))

    def test_cancel_during_transfer_then_retry_produces_complete_file(self):
        from media_downloader import create_downloader
        from yt_dlp.utils import DownloadCancelled
        dest = self.root / 'cancel-during-transfer'
        dest.mkdir()
        opts = self.opts(dest, audio='best')
        opts['postprocessors'] = []  # comparer exactement les octets téléchargés
        events = []

        def cancel(event):
            if event['status'] == 'downloading':
                events.append(event['downloaded_bytes'])
                raise DownloadCancelled()

        opts['progress_hooks'] = [cancel]
        with create_downloader(opts) as ydl:
            with self.assertRaises(DownloadCancelled):
                ydl.download([self.url + '/audio.wav'])
        self.assertTrue(events)
        self.assertEqual(list(dest.glob('*.wav')), [])
        self.assertTrue(list(dest.rglob('*.part')))
        opts['progress_hooks'] = [lambda event: None]
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([self.url + '/audio.wav']), 0)
        result = list(dest.glob('*.wav'))
        self.assertEqual(len(result), 1)
        digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(digest(result[0]), digest(self.source / 'audio.wav'))
        self.assertEqual(list(dest.rglob('*.part')), [])

    def test_cancellation_before_conversion_preserves_source(self):
        from media_downloader import create_downloader
        from yt_dlp.utils import DownloadCancelled
        dest = self.root / 'cancel-before-conversion'
        dest.mkdir()
        opts = self.opts(dest, kbps='128')

        def cancel(event):
            if event['postprocessor'] == 'TargetBitrateMP3' and event['status'] == 'started':
                raise DownloadCancelled()

        opts['postprocessor_hooks'] = [cancel]
        with create_downloader(opts) as ydl:
            with self.assertRaises(DownloadCancelled):
                ydl.download([self.url + '/original.mp3'])
        files = list(dest.rglob('*.mp3'))
        self.assertEqual(len(files), 1)
        info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                              capture_output=True, text=True).stderr
        self.assertRegex(info, r'Audio: mp3.*\b96 kb/s')

    def test_postprocessor_hooks_are_called(self):
        from media_downloader import create_downloader
        dest = self.root / 'hook-events'
        dest.mkdir()
        events = []
        opts = self.opts(dest, kbps='128')
        opts['postprocessor_hooks'] = [lambda event: events.append(event.copy())]
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([self.url + '/original.mp3']), 0)
        self.assertTrue(any(event['status'] == 'started' for event in events))
        self.assertTrue(any(event['status'] == 'finished' for event in events))
        self.assertTrue(any(event['postprocessor'] == 'TargetBitrateMP3' for event in events))

    def test_repeating_same_mp3_preserves_final_file(self):
        from media_downloader import create_downloader
        dest = self.root / 'repeated-mp3'
        dest.mkdir()
        opts = self.opts(dest, kbps='128')
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([self.url + '/original.mp3']), 0)
            first_outputs = ydl.final_outputs[:]
        result = list(dest.glob('*.mp3'))
        self.assertEqual(len(result), 1)
        self.assertEqual(first_outputs, [str(result[0].resolve())])
        before = hashlib.sha256(result[0].read_bytes()).hexdigest()
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([self.url + '/original.mp3']), 0)
            self.assertEqual(ydl.final_outputs, [str(result[0].resolve())])
        self.assertEqual(hashlib.sha256(result[0].read_bytes()).hexdigest(), before)

    def test_same_media_from_distinct_links_is_serialized_in_real_pipeline(self):
        from media_downloader import create_downloader
        dest = self.root / 'concurrent-same-media'
        dest.mkdir()
        downloading = threading.Event()
        release = threading.Event()
        second_started = threading.Event()
        second_lock_attempt = threading.Event()
        errors, existing = [], []

        def first_hook(event):
            if event['status'] == 'downloading' and not downloading.is_set():
                downloading.set()
                if not release.wait(5):
                    raise RuntimeError('transfert bloqué dans le test')

        def run(query, first=False):
            try:
                opts = self.opts(dest, kbps='128')
                if first:
                    opts['progress_hooks'] = [first_hook]
                else:
                    second_started.set()
                info = {'id': 'same-id', 'title': 'same-title', 'extractor': 'test',
                        'extractor_key': 'Generic', 'webpage_url': self.url + '/original.mp3?' + query,
                        'formats': [{'format_id': 'audio', 'url': self.url + '/original.mp3?' + query,
                                     'ext': 'mp3', 'vcodec': 'none', 'acodec': 'mp3'}]}
                with create_downloader(opts) as ydl:
                    ydl.process_ie_result(info, download=True)
                    existing.extend(ydl.existing_outputs)
            except Exception as error:
                errors.append(error)

        from unittest.mock import patch
        from media_downloader import _MEDIA_LOCKS
        original_acquire = _MEDIA_LOCKS.acquire
        first = threading.Thread(target=run, args=('one', True))
        second = threading.Thread(target=run, args=('two',))

        def observe_acquire(*args, **kwargs):
            if threading.current_thread() is second:
                second_lock_attempt.set()
            return original_acquire(*args, **kwargs)

        with patch.object(_MEDIA_LOCKS, 'acquire', side_effect=observe_acquire):
            first.start()
            try:
                self.assertTrue(downloading.wait(5))
                second.start()
                self.assertTrue(second_started.wait(5))
                self.assertTrue(second_lock_attempt.wait(5))
            finally:
                release.set()
                first.join(10)
                if second.ident is not None:
                    second.join(10)
        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(errors, [])
        files = list(dest.glob('*.mp3'))
        self.assertEqual(len(files), 1)
        self.assertEqual(len(existing), 1)
        info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                              capture_output=True, text=True).stderr
        self.assertRegex(info, r'Audio: mp3.*\b128 kb/s')

    def test_different_audio_qualities_do_not_reuse_existing_output(self):
        from media_downloader import create_downloader
        dest = self.root / 'multiple-qualities'
        dest.mkdir()
        for bitrate in ('96', '320'):
            with create_downloader(self.opts(dest, kbps=bitrate)) as ydl:
                self.assertEqual(ydl.download([self.url + '/audio.wav']), 0)
        files = list(dest.glob('*.mp3'))
        self.assertEqual(len(files), 2)
        for bitrate in ('96', '320'):
            matching = [path for path in files if f'mp3-{bitrate}k' in path.name]
            self.assertEqual(len(matching), 1)
            info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(matching[0])],
                                  capture_output=True, text=True).stderr
            self.assertRegex(info, rf'Audio: mp3.*\b{bitrate} kb/s')

    def test_existing_mp3_is_reencoded_to_selected_bitrate(self):
        from media_downloader import create_downloader
        for bitrate in ('32', '128', '320'):
            with self.subTest(bitrate=bitrate):
                dest = self.root / f'from-mp3-{bitrate}'
                dest.mkdir()
                with create_downloader(self.opts(dest, kbps=bitrate)) as ydl:
                    self.assertEqual(ydl.download([self.url + '/original.mp3']), 0)
                files = list(dest.glob('*.mp3'))
                self.assertEqual(len(files), 1)
                info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                      capture_output=True, text=True).stderr
                self.assertRegex(info, rf'Audio: mp3.*\b{bitrate} kb/s')
                self.assertFalse(list(dest.rglob('.boitier-*.mp3')))

    def test_m4a_and_original_modes(self):
        from media_downloader import create_downloader
        for mode, extension in [('m4a', 'm4a'), ('best', 'wav')]:
            with self.subTest(mode=mode):
                dest = self.root / f'audio-{mode}'
                dest.mkdir()
                with create_downloader(self.opts(dest, audio=mode)) as ydl:
                    self.assertEqual(ydl.download([self.url + '/audio.wav']), 0)
                files = list(dest.glob(f'*.{extension}'))
                self.assertEqual(len(files), 1)
                info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                      capture_output=True, text=True).stderr
                self.assertIn('Audio: aac' if mode == 'm4a' else 'Audio: pcm_s16le', info)

    def test_failed_reencoding_does_not_destroy_source(self):
        from unittest.mock import patch
        from media_downloader import create_downloader, TargetBitrateMP3PP
        dest = self.root / 'failed-conversion'
        dest.mkdir()
        with patch.object(TargetBitrateMP3PP, 'run_ffmpeg', side_effect=RuntimeError('erreur simulée')):
            with create_downloader(self.opts(dest, kbps='128')) as ydl:
                with self.assertRaises(RuntimeError):
                    ydl.download([self.url + '/original.mp3'])
        files = list(dest.rglob('*.mp3'))
        self.assertEqual(len(files), 1)
        info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                              capture_output=True, text=True).stderr
        self.assertRegex(info, r'Audio: mp3.*\b96 kb/s')
        self.assertFalse(list(dest.rglob('.boitier-*.mp3')))
        with create_downloader(self.opts(dest, kbps='128')) as ydl:
            self.assertEqual(ydl.download([self.url + '/original.mp3']), 0)
        final = list(dest.glob('*.mp3'))
        self.assertEqual(len(final), 1)
        info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(final[0])],
                              capture_output=True, text=True).stderr
        self.assertRegex(info, r'Audio: mp3.*\b128 kb/s')

    def test_direct_video_unknown_resolution_requires_opt_in(self):
        from media_downloader import create_downloader
        strict = self.root / 'direct-strict'
        strict.mkdir()
        strict_options = self.opts(strict, kind='video', height='144')
        strict_options['logger'] = QuietLogger()
        with create_downloader(strict_options) as ydl:
            with self.assertRaises(yt_dlp.utils.DownloadError):
                ydl.download([self.url + '/video.mp4'])
        allowed = self.root / 'direct-allowed'
        allowed.mkdir()
        with create_downloader(self.opts(allowed, kind='video', height='144', allow_unknown_height=True)) as ydl:
            self.assertEqual(ydl.download([self.url + '/video.mp4']), 0)
        files = list(allowed.glob('*.mkv'))
        self.assertEqual(len(files), 1)
        stream = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                capture_output=True, text=True).stderr
        self.assertRegex(stream, r'Video: .*320x240')  # au-dessus du plafond : option explicite

    def test_repeating_same_mkv_preserves_final_file(self):
        from media_downloader import create_downloader
        dest = self.root / 'existing-video'
        dest.mkdir()
        url = self.url + '/video.mp4'
        opts = self.opts(dest, kind='video', height='720', allow_unknown_height=True)
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([url]), 0)
            first_outputs = ydl.final_outputs[:]
        files = list(dest.glob('*.mkv'))
        self.assertEqual(len(files), 1)
        self.assertEqual(first_outputs, [str(files[0].resolve())])
        digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        original = digest(files[0])
        stamp = files[0].stat().st_mtime_ns
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([url]), 0)
            self.assertEqual(ydl.existing_outputs, [str(files[0])])
            self.assertEqual(ydl.final_outputs, [str(files[0].resolve())])
        self.assertEqual((digest(files[0]), files[0].stat().st_mtime_ns), (original, stamp))

    def test_compact_mode_downscales_and_keeps_audio_for_both_containers(self):
        from media_downloader import create_downloader
        base = {'id': 'small', 'title': 'compact', 'extractor': 'test', 'extractor_key': 'Generic',
                'webpage_url': self.url + '/video.mp4',
                'formats': [{'format_id': '240', 'url': self.url + '/video.mp4',
                             'ext': 'mp4', 'height': 240, 'width': 320,
                             'vcodec': 'avc1', 'acodec': 'aac'}]}
        for container in ('mp4', 'mkv'):
            with self.subTest(container=container):
                dest = self.root / f'compact-{container}'
                dest.mkdir()
                opts = self.opts(dest, kind='video', height='144', compact_video=True,
                                 video_format=container)
                with create_downloader(opts) as ydl:
                    ydl.process_ie_result(dict(base), download=True)
                files = list(dest.glob(f'*.{container}'))
                self.assertEqual(len(files), 1)
                result = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                        capture_output=True, text=True).stderr
                self.assertRegex(result, r'Video: h264.*192x144')
                self.assertIn('Audio: aac', result)
                self.assertFalse(list(dest.rglob('.boitier-compact-*')))
                with create_downloader(opts) as ydl:
                    ydl.process_ie_result(dict(base), download=True)
                    self.assertEqual(ydl.existing_outputs, [str(files[0])])

    def test_compact_conversion_retry_after_failure_does_not_accept_source_as_final(self):
        from unittest.mock import patch
        from media_downloader import create_downloader, CompactVideoPP
        from yt_dlp.utils import DownloadError, PostProcessingError
        dest = self.root / 'compact-retry'
        dest.mkdir()
        opts = self.opts(dest, kind='video', height='144', compact_video=True,
                         video_format='mp4', allow_unknown_height=True)
        opts['logger'] = QuietLogger()
        with patch.object(CompactVideoPP, 'run_ffmpeg', side_effect=PostProcessingError('test failure')):
            with create_downloader(opts) as ydl:
                with self.assertRaises(DownloadError):
                    ydl.download([self.url + '/video.mp4'])
        self.assertFalse(list(dest.glob('*.mp4')))
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([self.url + '/video.mp4']), 0)
            self.assertEqual(ydl.existing_outputs, [])
        files = list(dest.glob('*.mp4'))
        self.assertEqual(len(files), 1)
        result = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                capture_output=True, text=True).stderr
        self.assertRegex(result, r'Video: h264.*192x144')

    def test_compact_mode_does_not_upscale_small_video(self):
        from media_downloader import create_downloader
        dest = self.root / 'compact-no-upscale'
        dest.mkdir()
        opts = self.opts(dest, kind='video', height='720', compact_video=True,
                         video_format='mp4', allow_unknown_height=True)
        with create_downloader(opts) as ydl:
            self.assertEqual(ydl.download([self.url + '/video.mp4']), 0)
        files = list(dest.glob('*.mp4'))
        self.assertEqual(len(files), 1)
        result = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                capture_output=True, text=True).stderr
        self.assertRegex(result, r'Video: h264.*320x240')

    def test_compact_failure_and_cancel_preserve_source_and_remove_temp(self):
        from unittest.mock import patch
        from media_downloader import CompactVideoPP, SafeYoutubeDL
        from yt_dlp.utils import DownloadCancelled, PostProcessingError
        dest = self.root / 'compact-failure'
        dest.mkdir()
        source = dest / 'source.mp4'
        source.write_bytes(b'original-video')
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled):
                with SafeYoutubeDL({'quiet': True}, cancelled=lambda: cancelled) as ydl:
                    pp = CompactVideoPP(ydl, height=144, target_format='mp4')
                    def fake_ffmpeg(inp, out, opts):
                        Path(out).write_bytes(b'partial')
                        if not cancelled:
                            raise PostProcessingError('ffmpeg error')
                    with patch.object(pp, 'run_ffmpeg', side_effect=fake_ffmpeg):
                        with self.assertRaises(DownloadCancelled if cancelled else PostProcessingError):
                            pp.run({'filepath': str(source), 'ext': 'mp4', 'vcodec': 'h264'})
                self.assertEqual(source.read_bytes(), b'original-video')
                self.assertFalse(list(dest.glob('.boitier-compact-*')))

    def test_mp4_and_mkv_single_source_are_distinct_and_preserved(self):
        from media_downloader import create_downloader
        dest = self.root / 'video-both-containers'
        dest.mkdir()
        url = self.url + '/video.mp4'
        files = {}
        for container in ('mkv', 'mp4'):
            opts = self.opts(dest, kind='video', video_format=container, height='720', allow_unknown_height=True)
            with create_downloader(opts) as ydl:
                self.assertEqual(ydl.download([url]), 0)
                recorded = ydl.final_outputs[:]
            files[container] = list(dest.glob(f'*.{container}'))
            self.assertEqual(len(files[container]), 1)
            self.assertEqual(recorded, [str(files[container][0].resolve())])
            info = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[container][0])],
                                  capture_output=True, text=True).stderr
            self.assertRegex(info, r'Video: .*320x240')
            self.assertIn('Audio: aac', info)
        before = {kind: hashlib.sha256(paths[0].read_bytes()).digest() for kind, paths in files.items()}
        for container in ('mkv', 'mp4'):
            opts = self.opts(dest, kind='video', video_format=container, height='720', allow_unknown_height=True)
            with create_downloader(opts) as ydl:
                self.assertEqual(ydl.download([url]), 0)
                self.assertEqual(ydl.existing_outputs, [str(files[container][0])])
                self.assertEqual(ydl.final_outputs, [str(files[container][0].resolve())])
            self.assertEqual(hashlib.sha256(files[container][0].read_bytes()).digest(), before[container])

    def test_mp4_remux_from_mkv_and_failed_remux_keeps_source(self):
        from media_downloader import SafeVideoRemuxerPP
        from yt_dlp.utils import PostProcessingError
        dest = self.root / 'remux-checks'
        dest.mkdir()
        source = dest / 'compatible.mkv'
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-i',
                        str(self.source / 'video.mp4'), '-c', 'copy', str(source)], check=True)
        with yt_dlp.YoutubeDL({'quiet': True, 'ffmpeg_location': FFMPEG}) as ydl:
            pp = SafeVideoRemuxerPP(ydl, preferedformat='mp4')
            obsolete, info = pp.run({'filepath': str(source), 'ext': 'mkv', 'vcodec': 'h264'})
        self.assertEqual(info['ext'], 'mp4')
        self.assertTrue(Path(info['filepath']).exists())
        self.assertEqual(obsolete, [str(source)])
        info_text = subprocess.run([FFMPEG, '-hide_banner', '-i', info['filepath']],
                                   capture_output=True, text=True).stderr
        self.assertIn('Audio: aac', info_text)

        incompatible = dest / 'incompatible.nut'
        subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                        '-i', 'color=c=blue:s=160x144:r=2:d=1', '-c:v', 'rawvideo',
                        str(incompatible)], check=True)
        digest = hashlib.sha256(incompatible.read_bytes()).digest()
        with yt_dlp.YoutubeDL({'quiet': True, 'ffmpeg_location': FFMPEG, 'logger': QuietLogger()}) as ydl:
            pp = SafeVideoRemuxerPP(ydl, preferedformat='mp4')
            with self.assertRaises(PostProcessingError):
                pp.run({'filepath': str(incompatible), 'ext': 'nut', 'vcodec': 'rawvideo'})
        self.assertEqual(hashlib.sha256(incompatible.read_bytes()).digest(), digest)
        self.assertFalse((dest / 'incompatible.mp4').exists())
        self.assertFalse(list(dest.glob('.boitier-*.mp4')))

    def test_mp4_merge_video_and_audio_streams(self):
        from media_downloader import create_downloader
        dest = self.root / 'merged-mp4'
        dest.mkdir()
        info = {'id': 'mp4merge', 'title': 'video-fusion', 'extractor': 'test',
                'extractor_key': 'Generic', 'webpage_url': self.url + '/video-only.mp4',
                'formats': [
                    {'format_id': 'audio', 'url': self.url + '/audio-only.m4a',
                     'ext': 'm4a', 'vcodec': 'none', 'acodec': 'aac'},
                    {'format_id': 'video', 'url': self.url + '/video-only.mp4',
                     'ext': 'mp4', 'height': 240, 'width': 320,
                     'vcodec': 'avc1.4d401e', 'acodec': 'none'},
                ]}
        with create_downloader(self.opts(dest, kind='video', video_format='mp4', height='240')) as ydl:
            ydl.process_ie_result(info, download=True)
        files = list(dest.glob('*.mp4'))
        self.assertEqual(len(files), 1)
        stream = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                capture_output=True, text=True).stderr
        self.assertRegex(stream, r'Video: .*320x240')
        self.assertIn('Audio: aac', stream)

    def test_every_video_resolution_ceiling_with_real_files(self):
        from media_downloader import create_downloader
        formats = []
        for height in (144, 240, 360, 480, 720):
            width = int(height * 16 / 9) // 2 * 2
            source = self.source / f'video-{height}.mp4'
            subprocess.run([FFMPEG, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                            '-i', f'color=c=blue:s={width}x{height}:r=2:d=1',
                            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)], check=True)
            formats.append({'format_id': str(height), 'url': self.url + '/' + source.name,
                            'ext': 'mp4', 'height': height, 'width': width,
                            'vcodec': 'avc1.4d401e', 'acodec': 'none'})
        formats.insert(0, {'format_id': 'audio', 'url': self.url + '/audio-only.m4a',
                           'ext': 'm4a', 'vcodec': 'none', 'acodec': 'aac'})
        for height in (144, 240, 360, 480, 720):
            with self.subTest(height=height):
                dest = self.root / f'ceiling-{height}'
                dest.mkdir()
                info = {'id': f'video-{height}', 'title': 'video', 'extractor': 'test',
                        'extractor_key': 'Generic', 'webpage_url': self.url + '/video.mp4',
                        'formats': [item.copy() for item in formats]}
                with create_downloader(self.opts(dest, kind='video', height=str(height))) as ydl:
                    ydl.process_ie_result(info, download=True)
                files = list(dest.glob('*.mkv'))
                self.assertEqual(len(files), 1)
                stream = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                        capture_output=True, text=True).stderr
                self.assertRegex(stream, rf'Video: .*\d+x{height}\b')
                self.assertIn('Audio: aac', stream)

    def test_video_and_audio_streams_are_merged(self):
        from media_downloader import create_downloader
        dest = self.root / 'merged-result'
        dest.mkdir()
        info = {'id': 'merge', 'title': 'video-fusion', 'extractor': 'test',
                'extractor_key': 'Generic', 'webpage_url': self.url + '/video-only.mp4',
                'formats': [
                    {'format_id': 'audio', 'url': self.url + '/audio-only.m4a',
                     'ext': 'm4a', 'vcodec': 'none', 'acodec': 'aac'},
                    {'format_id': 'video', 'url': self.url + '/video-only.mp4',
                     'ext': 'mp4', 'height': 240, 'width': 320,
                     'vcodec': 'avc1.4d401e', 'acodec': 'none'},
                ]}
        with create_downloader(self.opts(dest, kind='video', height='240')) as ydl:
            ydl.process_ie_result(info, download=True)
        files = list(dest.glob('*.mkv'))
        self.assertEqual(len(files), 1)
        stream = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                capture_output=True, text=True).stderr
        self.assertRegex(stream, r'Video: .*320x240')
        self.assertIn('Audio: aac', stream)

    def test_video_with_known_resolution_and_without_admissible_format(self):
        from media_downloader import create_downloader
        dest = self.root / 'video-result'
        dest.mkdir()
        info = {'id': 'test', 'title': 'video-test', 'extractor': 'test',
                'extractor_key': 'Generic', 'webpage_url': self.url + '/video.mp4',
                'formats': [{'format_id': '240', 'url': self.url + '/video.mp4',
                             'ext': 'mp4', 'height': 240, 'width': 320,
                             'vcodec': 'avc1', 'acodec': 'aac'}]}
        with create_downloader(self.opts(dest, kind='video', height='240')) as ydl:
            ydl.process_ie_result(info.copy(), download=True)
        files = list(dest.glob('*.mkv'))
        self.assertEqual(len(files), 1)
        stream = subprocess.run([FFMPEG, '-hide_banner', '-i', str(files[0])],
                                capture_output=True, text=True).stderr
        self.assertRegex(stream, r'Video: .*320x240')
        self.assertIn('Audio: aac', stream)
        # Aucun fichier ne doit être téléchargé si la limite est inférieure à 240p.
        empty = self.root / 'video-refuse'
        empty.mkdir()
        with create_downloader(self.opts(empty, kind='video', height='144')) as ydl:
            with self.assertRaises(yt_dlp.utils.ExtractorError):
                ydl.process_ie_result(info.copy(), download=True)
        self.assertFalse(list(empty.glob('*.mkv')))


if __name__ == '__main__':
    unittest.main()
