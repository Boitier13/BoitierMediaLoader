import unittest
from media_selections import SelectionState

FORMATS = {'MP3 (compatible partout)': 'mp3', 'M4A (conversion si nécessaire)': 'm4a',
           'Original (le plus rapide)': 'best'}
BITRATES = ['32', '96', '128', '320']
HEIGHTS = ['144', '240', '480', '720']


class SelectionTests(unittest.TestCase):
    def make(self, values=None):
        return SelectionState(values or {}, FORMATS, BITRATES, HEIGHTS)

    def test_independent_selections_survive_switches(self):
        state = self.make()
        state.remember('audio', 'MP3 (compatible partout)', '320')
        state.remember('video', 'MP4', '720')
        self.assertEqual(state.as_config(), {'format_audio': 'MP3 (compatible partout)',
                                            'format_video': 'MP4', 'kbps': '320', 'hauteur': '720'})
        state.remember('audio', 'M4A (conversion si nécessaire)', '320')
        self.assertEqual(state.bitrate, '320')
        self.assertEqual(state.height, '720')
        self.assertEqual(state.video_format, 'MP4')

    def test_old_label_and_invalid_values(self):
        state = self.make({'format_audio': 'M4A (sans conversion, rapide)',
                           'kbps': 'not a rate', 'hauteur': '9999'})
        self.assertEqual(state.audio_format, 'M4A (conversion si nécessaire)')
        self.assertEqual((state.bitrate, state.height), ('96', '480'))
        self.assertEqual(state.video_format, 'MKV')
        state.remember('audio', 'invalid', '999')
        self.assertEqual((state.audio_format, state.bitrate), ('M4A (conversion si nécessaire)', '96'))


if __name__ == '__main__':
    unittest.main()
