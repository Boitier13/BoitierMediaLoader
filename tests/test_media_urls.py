import tempfile
from pathlib import Path
import unittest

from media_urls import is_rumble_url, normalize_urls, read_link_file


class UrlTests(unittest.TestCase):
    def test_read_text_files_utf8_bom_utf16_and_reject_binary(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'liens.txt'
            text = 'https://example.test/un\nhttps://example.test/deux\n'
            for encoding in ('utf-8', 'utf-8-sig', 'utf-16'):
                path.write_bytes(text.encode(encoding))
                self.assertEqual(read_link_file(path), text)
            path.write_bytes(b'not text\x00\x01')
            with self.assertRaises(ValueError):
                read_link_file(path)
            path.write_bytes(b'\xffgarbage')
            with self.assertRaises(UnicodeError):
                read_link_file(path)

    def test_valid_platform_urls_and_bare_domain(self):
        text = ('https://www.youtube.com/watch?v=YE7VzlLtp-4\n'
                'odysee.com/@Mantega:1/First-day-LBRY:1\n'
                'https://t.me/europa_press/613\n'
                'https://rumble.com/vdmum1-title.html')
        urls, ignored = normalize_urls(text)
        self.assertEqual(len(urls), 4)
        self.assertEqual(urls[1], 'https://odysee.com/@Mantega:1/First-day-LBRY:1')
        self.assertEqual(ignored, [])

    def test_bad_schemes_hosts_and_ports_are_rejected(self):
        text = 'ftp://example.com/video https:///video http://:80/x https://host:999999/x https://[broken/x'
        urls, ignored = normalize_urls(text)
        self.assertEqual(urls, [])
        self.assertEqual(len(ignored), 5)

    def test_preserve_original_query_and_direct_http(self):
        values = ['http://127.0.0.1:1234/video.mp4?key=a%2Bb&x=2', 'HTTPS://example.com/a']
        self.assertEqual(normalize_urls('\n'.join(values)), (values, []))

    def test_rumble_domain_matching_has_strict_boundaries(self):
        for url in ('https://rumble.com/v123', 'https://www.rumble.com/embed/x',
                    'https://RUMBLE.COM./v123'):
            with self.subTest(url=url):
                self.assertTrue(is_rumble_url(url))
        for url in ('https://notrumble.com/x', 'https://rumble.com.example.org/x',
                    'https://d4.ads.rmbl.ws/c', 'https://example.org/?url=rumble.com',
                    'https://[broken'):
            with self.subTest(url=url):
                self.assertFalse(is_rumble_url(url))

    def test_ignore_non_urls(self):
        self.assertEqual(normalize_urls('  bonjour\n   '), ([], ['bonjour']))
        self.assertEqual(normalize_urls(''), ([], []))


if __name__ == '__main__':
    unittest.main()
