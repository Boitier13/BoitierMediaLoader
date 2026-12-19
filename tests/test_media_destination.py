from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from media_destination import prepare_destination


class DestinationTests(unittest.TestCase):
    def test_creates_directory_without_leaving_temp_files(self):
        with tempfile.TemporaryDirectory() as parent:
            target = Path(parent) / 'un' / 'deux'
            self.assertEqual(prepare_destination(str(target)), str(target))
            self.assertTrue(target.is_dir())
            self.assertEqual(list(target.iterdir()), [])

    def test_rejects_empty_and_existing_file(self):
        with self.assertRaises(ValueError):
            prepare_destination('  ')
        with tempfile.TemporaryDirectory() as parent:
            path = Path(parent) / 'file'
            path.write_text('important', encoding='utf-8')
            with self.assertRaises(OSError):
                prepare_destination(str(path))
            self.assertEqual(path.read_text(encoding='utf-8'), 'important')

    def test_permission_error_is_not_hidden(self):
        with tempfile.TemporaryDirectory() as parent:
            with patch('media_destination.tempfile.mkstemp', side_effect=PermissionError('refusé')):
                with self.assertRaises(PermissionError):
                    prepare_destination(parent)


if __name__ == '__main__':
    unittest.main()
