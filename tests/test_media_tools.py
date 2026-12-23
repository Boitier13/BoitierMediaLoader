import subprocess
import unittest
from unittest.mock import patch

from media_tools import bundled_ffmpeg, check_ffmpeg


class FFmpegChecks(unittest.TestCase):
    @patch('media_tools.subprocess.run')
    def test_valid_ffmpeg(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, 'ffmpeg version 7.0\n', '')
        self.assertEqual(check_ffmpeg('/some/ffmpeg'), (True, ''))
        self.assertEqual(run.call_args.args[0], ['/some/ffmpeg', '-version'])
        self.assertFalse(run.call_args.kwargs.get('shell', False))

    @patch('media_tools.subprocess.run')
    def test_wrong_program_and_failed_exit(self, run):
        for code, stdout in ((0, 'other program'), (1, 'ffmpeg version 7')):
            run.return_value = subprocess.CompletedProcess([], code, stdout, '')
            self.assertFalse(check_ffmpeg('wrong')[0])

    @patch('media_tools.subprocess.run')
    def test_unlaunchable_and_timeout(self, run):
        for error in (OSError('permission denied'), subprocess.TimeoutExpired('ffmpeg', 5)):
            run.side_effect = error
            self.assertFalse(check_ffmpeg('bad')[0])

    def test_bundled_ffmpeg_found(self):
        import sys
        from types import SimpleNamespace
        with patch.dict(sys.modules, {'imageio_ffmpeg': SimpleNamespace(get_ffmpeg_exe=lambda: '/local/ffmpeg')}):
            self.assertEqual(bundled_ffmpeg(), '/local/ffmpeg')

    def test_bundled_ffmpeg_missing_or_broken(self):
        import sys
        from types import SimpleNamespace
        with patch.dict(sys.modules, {'imageio_ffmpeg': None}):
            self.assertIsNone(bundled_ffmpeg())
        def fail():
            raise RuntimeError('missing binary')
        with patch.dict(sys.modules, {'imageio_ffmpeg': SimpleNamespace(get_ffmpeg_exe=fail)}):
            self.assertIsNone(bundled_ffmpeg())


if __name__ == '__main__':
    unittest.main()
