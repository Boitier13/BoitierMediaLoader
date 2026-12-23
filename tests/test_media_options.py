import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from media_options import NETWORK_DEFAULTS, load_grouping, load_network_options, load_notification_options, validate_network_options
from media_destination import grouped_destination


class AdvancedOptionsTests(unittest.TestCase):
    def test_defaults_and_validation(self):
        self.assertEqual(load_network_options({}), NETWORK_DEFAULTS)
        self.assertEqual(load_network_options({'timeout_seconds': -1, 'download_retries': '3'}),
                         dict(NETWORK_DEFAULTS, download_retries=3))
        for values in ({'timeout_seconds': 4}, {'download_retries': 21},
                       {'fragment_workers': True}, {'fragment_workers': '２'}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_network_options(values)
        self.assertEqual(load_grouping({'folder_grouping': []}), 'none')

    def test_notification_defaults_and_invalid_values(self):
        self.assertEqual(load_notification_options({}), {'completion_sound': True, 'completion_popup': False})
        self.assertEqual(load_notification_options({'completion_sound': False, 'completion_popup': True}),
                         {'completion_sound': False, 'completion_popup': True})
        self.assertEqual(load_notification_options({'completion_sound': 'false', 'completion_popup': 1}),
                         {'completion_sound': True, 'completion_popup': False})

    def test_grouping_and_external_symlink(self):
        with TemporaryDirectory() as root, TemporaryDirectory() as other:
            self.assertEqual(grouped_destination(root, 'none', 'audio'), root)
            self.assertEqual(grouped_destination(root, 'type', 'video'), str(Path(root) / 'Videos'))
            link = Path(root) / 'Audio'
            try:
                link.symlink_to(other, target_is_directory=True)
            except (OSError, NotImplementedError):
                return  # Windows sans privilège de création de liens symboliques.
            with self.assertRaises(ValueError):
                grouped_destination(root, 'type', 'audio')
