import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from media_config import config_path, load_config, save_config


class ConfigTests(unittest.TestCase):
    def test_absent_then_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'reglages.json'
            self.assertEqual(load_config(path), {})
            save_config(path, {'theme': 'Clair', 'dossier': 'Musique/été'})
            self.assertEqual(load_config(path), {'theme': 'Clair', 'dossier': 'Musique/été'})
            self.assertEqual(list(Path(folder).glob('.reglages-*')), [])

    def test_config_location_and_creation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'BoitierMediaLoader' / 'reglages.json'
            import os
            if os.name == 'nt':
                self.assertEqual(config_path('application', True, {'LOCALAPPDATA': folder}), path)
            save_config(path, {'theme': 'Clair'})
            self.assertEqual(load_config(path)['theme'], 'Clair')
            self.assertEqual(config_path('application', False), Path('application') / 'reglages.json')

    def test_invalid_json_and_wrong_type(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'reglages.json'
            for content in ('{bad json', '[]', 'null'):
                path.write_text(content, encoding='utf-8')
                with self.subTest(content=content), self.assertRaises(ValueError):
                    load_config(path)

    def test_failed_replace_preserves_existing_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'reglages.json'
            save_config(path, {'theme': 'Sombre'})
            with patch('media_config.os.replace', side_effect=OSError('refusé')):
                with self.assertRaises(OSError):
                    save_config(path, {'theme': 'Clair'})
            self.assertEqual(load_config(path), {'theme': 'Sombre'})
            self.assertEqual(list(Path(folder).glob('.reglages-*')), [])


if __name__ == '__main__':
    unittest.main()
