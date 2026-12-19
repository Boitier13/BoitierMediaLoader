"""Reconnaissance locale des liens : ne teste ni réseau ni disponibilité des sites."""
import unittest

try:
    from yt_dlp.extractor.youtube import YoutubeIE
    from yt_dlp.extractor.lbry import LBRYIE
    from yt_dlp.extractor.rumble import RumbleIE
    from yt_dlp.extractor.telegram import TelegramEmbedIE
except ImportError:
    YoutubeIE = None


@unittest.skipUnless(YoutubeIE, 'yt-dlp non installé')
class SiteMatchingTests(unittest.TestCase):
    def test_representative_public_urls_match_extractors(self):
        cases = [
            (YoutubeIE, 'https://www.youtube.com/watch?v=YE7VzlLtp-4'),
            (LBRYIE, 'https://odysee.com/@Mantega:1/First-day-LBRY:1'),
            (RumbleIE, 'https://rumble.com/vdmum1-moose-the-dog-helps-girls-dig-a-snow-fort.html'),
            (TelegramEmbedIE, 'https://t.me/europa_press/613'),
        ]
        for extractor, url in cases:
            with self.subTest(extractor=extractor.IE_NAME):
                self.assertTrue(extractor.suitable(url))


if __name__ == '__main__':
    unittest.main()
