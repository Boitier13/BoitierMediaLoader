"""Garanties de compatibilité et de ressources de l'identité visuelle Windows."""
from pathlib import Path
import struct
import unittest

from app_version import APP_NAME

ROOT = Path(__file__).resolve().parent.parent


class BrandingTests(unittest.TestCase):
    def test_ico_contains_all_common_sizes(self):
        data = (ROOT / 'assets/icon/boitier.ico').read_bytes()
        reserved, kind, count = struct.unpack_from('<HHH', data)
        self.assertEqual((reserved, kind), (0, 1))
        self.assertGreaterEqual(count, 6)
        entries = [struct.unpack_from('<BBBBHHII', data, 6 + i * 16) for i in range(count)]
        sizes = {(width or 256, height or 256) for width, height, *_ in entries}
        self.assertTrue({(16, 16), (32, 32), (48, 48), (256, 256)} <= sizes)
        for *_, length, offset in entries:
            self.assertGreater(length, 0)
            self.assertLessEqual(offset + length, len(data))

    def test_installer_preserves_upgrade_identity(self):
        self.assertEqual(APP_NAME, 'Boitier Media Downloader')
        installer = (ROOT / 'packaging/BoitierMediaLoader.iss').read_text(encoding='utf-8')
        self.assertIn('#define MyAppName "' + APP_NAME + '"', installer)
        self.assertIn('AppId={{50F634D2-F29F-43CE-9B38-2DF8C09B70A3}', installer)
        self.assertIn('OutputBaseFilename=BoitierMediaLoader-Installation-', installer)
        self.assertIn('DefaultDirName={localappdata}\\Programs\\BoitierMediaLoader', installer)
        self.assertIn('SetupIconFile=..\\assets\\icon\\boitier.ico', installer)
