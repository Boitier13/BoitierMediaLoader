from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from media_destination import prepare_destination, validated_media_output


class DestinationTests(unittest.TestCase):
    def test_only_final_media_in_destination_is_openable(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent) / 'downloads'
            root.mkdir()
            nested = root / 'playlist'
            nested.mkdir()
            media = nested / 'test.mp3'
            media.write_bytes(b'media')
            other = Path(parent) / 'outside.mp3'
            other.write_bytes(b'other')
            executable = root / 'program.exe'
            executable.write_bytes(b'program')
            temporary = root / '.boitier-temp'
            temporary.mkdir()
            unfinished = temporary / 'partial.mp3'
            unfinished.write_bytes(b'partial')
            self.assertEqual(validated_media_output(str(media), str(root), 'mp3'), str(media.resolve()))
            for invalid in (other, executable, unfinished, root, root / 'absent.mp3'):
                self.assertIsNone(validated_media_output(str(invalid), str(root)))
            self.assertIsNone(validated_media_output(str(media), str(root), 'mkv'))
            link = root / 'external.mp3'
            try:
                link.symlink_to(other)
            except (OSError, NotImplementedError):
                pass
            else:
                self.assertIsNone(validated_media_output(str(link), str(root), 'mp3'))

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
