import unittest

from media_engine import build_ydl_options

try:
    import yt_dlp
except ImportError:
    yt_dlp = None


def options(**changes):
    values = dict(kind='audio', audio='mp3', kbps='96', height='480', playlist=False,
                  thumb=False, turbo=False, aria2c=None, cookies='Aucun',
                  folder='downloads', ffmpeg=None)
    values.update(changes)
    return build_ydl_options(values, lambda _: None, lambda _: None, None)


class EngineTests(unittest.TestCase):
    def test_network_options_are_applied_and_defaults_preserved(self):
        defaults = options()
        self.assertEqual((defaults['socket_timeout'], defaults['retries'],
                          defaults['fragment_retries'], defaults['concurrent_fragment_downloads']), (30, 10, 10, 8))
        changed = options(timeout_seconds=55, download_retries=2, fragment_workers=3)
        self.assertEqual((changed['socket_timeout'], changed['retries'],
                          changed['fragment_retries'], changed['concurrent_fragment_downloads']), (55, 2, 2, 3))
        with self.assertRaises(ValueError):
            options(fragment_workers=9)

    def test_packaged_javascript_runtime_is_forwarded(self):
        values = dict(kind='audio', audio='mp3', kbps='96', height='480', playlist=False,
                      thumb=False, turbo=False, aria2c=None, cookies='Aucun',
                      folder='downloads', ffmpeg=None)
        result = build_ydl_options(values, lambda _: None, lambda _: None, None,
                                   deno='installed/deno.exe')
        self.assertEqual(result['js_runtimes']['deno'], {'path': 'installed/deno.exe'})

    def test_all_mp3_bitrates_are_forwarded(self):
        for bitrate in ('32', '48', '64', '96', '128', '160', '192', '256', '320'):
            with self.subTest(bitrate=bitrate):
                pp = options(kbps=bitrate)['postprocessors'][0]
                self.assertEqual((pp['preferredcodec'], pp['preferredquality']), ('mp3', bitrate))

    def test_audio_modes_and_optional_settings(self):
        m4a = options(audio='m4a', playlist=True, cookies='Firefox', thumb=True)
        self.assertEqual(m4a['format'], 'bestaudio[ext=m4a]/bestaudio/best')
        self.assertFalse(m4a['noplaylist'])
        self.assertEqual(m4a['cookiesfrombrowser'], ('firefox',))
        self.assertTrue(m4a['writethumbnail'])
        original = options(audio='best')
        self.assertNotIn('FFmpegExtractAudio', [p['key'] for p in original['postprocessors']])

    def test_video_output_is_mkv_for_merged_and_single_stream(self):
        video = options(kind='video')
        self.assertEqual(video['merge_output_format'], 'mkv')
        self.assertIn({'key': 'FFmpegVideoRemuxer', 'preferedformat': 'mkv'}, video['postprocessors'])

    def test_mp4_output_and_invalid_format(self):
        video = options(kind='video', video_format='mp4')
        self.assertEqual(video['merge_output_format'], 'mp4')
        self.assertIn({'key': 'FFmpegVideoRemuxer', 'preferedformat': 'mp4'}, video['postprocessors'])
        with self.assertRaises(ValueError):
            options(kind='video', video_format='avi')

    def test_video_never_has_unrestricted_fallback(self):
        for height in ('144', '240', '360', '480', '720'):
            with self.subTest(height=height):
                selector = options(kind='video', height=height)['format']
                self.assertTrue(all(f'height<={height}' in alternative for alternative in selector.split('/')))

    def test_compact_mode_is_opt_in_and_uses_separate_profile(self):
        standard = options(kind='video', height='144')
        compact = options(kind='video', height='144', video_format='mp4', compact_video=True)
        self.assertTrue(compact['format'].endswith('/worstvideo+worstaudio/worst'))
        self.assertEqual(compact['merge_output_format'], 'mkv')
        self.assertIn({'key': 'CompactVideo', 'height': 144, 'target_format': 'mp4'}, compact['postprocessors'])
        self.assertNotEqual(standard['outtmpl'], compact['outtmpl'])
        with self.assertRaises(ValueError):
            options(kind='video', height='0', compact_video=True)

    def test_unknown_height_fallback_is_explicitly_opted_in(self):
        strict = options(kind='video', height='144')['format']
        allowed = options(kind='video', height='144', allow_unknown_height=True)['format']
        self.assertEqual(allowed, strict + '/b[height<=?144]')

    def test_turbo_requires_binary(self):
        self.assertNotIn('external_downloader', options(turbo=True))
        self.assertEqual(options(turbo=True, aria2c='aria2c')['external_downloader']['http'], 'aria2c')

    @unittest.skipUnless(yt_dlp, 'yt-dlp non installé')
    def test_unknown_fallback_does_not_accept_known_oversized_video(self):
        ydl = yt_dlp.YoutubeDL({'quiet': True})
        selector = ydl.build_format_selector(options(kind='video', height='144',
                                                     allow_unknown_height=True)['format'])
        base = {'url': 'https://example.test/video', 'ext': 'mp4',
                'vcodec': 'h264', 'acodec': 'aac'}
        self.assertEqual(ydl._select_formats([{**base, 'format_id': 'too-big', 'height': 240}], selector), [])
        selected = ydl._select_formats([{**base, 'format_id': 'unknown'}], selector)
        self.assertEqual([item['format_id'] for item in selected], ['unknown'])

    @unittest.skipUnless(yt_dlp, 'yt-dlp non installé')
    def test_real_ytdlp_selector_respects_ceiling(self):
        # Données synthétiques : vérifie le sélecteur réel sans requête réseau.
        ydl = yt_dlp.YoutubeDL({'quiet': True})
        formats = [
            {'format_id': '360', 'url': 'https://example.test/360', 'ext': 'mp4',
             'height': 360, 'vcodec': 'avc1', 'acodec': 'aac'},
            {'format_id': '720', 'url': 'https://example.test/720', 'ext': 'mp4',
             'height': 720, 'vcodec': 'avc1', 'acodec': 'aac'},
        ]
        for ceiling, expected in [('144', []), ('360', ['360']), ('720', ['720'])]:
            selector = ydl.build_format_selector(options(kind='video', height=ceiling)['format'])
            selected = ydl._select_formats(formats, selector)
            self.assertEqual([item['format_id'] for item in selected], expected)


if __name__ == '__main__':
    unittest.main()
