import hashlib
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import update_helper


class UpdateRollbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = self.root / 'application'
        self.app.mkdir()
        self.exe = self.app / 'BoitierMediaLoader.exe'
        self.exe.write_text('ancienne')
        (self.app / 'unins000.exe').write_text('uninstaller')
        self.installer = self.root / 'setup.exe'
        self.installer.write_bytes(b'setup')
        self.state = self.root / 'donnees' / 'mises-a-jour'
        self.state.mkdir(parents=True)
        self.settings = self.state.parent / 'reglages.json'
        self.settings.write_text('mes donnees')
        self.args = SimpleNamespace(app=str(self.app), installer=str(self.installer), pid=42,
                                    state=str(self.state), sha256=hashlib.sha256(b'setup').hexdigest())

    def installer_run(self, *args, **kwargs):
        self.exe.write_text('nouvelle')
        return SimpleNamespace(returncode=0)

    def test_success_preserves_old_until_startup_confirmation(self):
        def launch(args):
            self.assertEqual(len(list(self.root.glob('application.sauvegarde-*'))), 1)
            Path(args[-1]).write_text('OK')
            return SimpleNamespace(poll=lambda: None)
        with patch.object(update_helper, 'wait_for_process'), \
             patch.object(update_helper.subprocess, 'run', side_effect=self.installer_run), \
             patch.object(update_helper.subprocess, 'Popen', side_effect=launch):
            update_helper.run_update(self.args)
        self.assertEqual(self.exe.read_text(), 'nouvelle')
        self.assertEqual(self.settings.read_text(), 'mes donnees')
        self.assertEqual(list(self.root.glob('application.sauvegarde-*')), [])

    def test_failed_start_restores_old_and_keeps_failed_files(self):
        launched = []
        def launch(args):
            launched.append(args)
            return SimpleNamespace(poll=lambda: 1)
        with patch.object(update_helper, 'wait_for_process'), \
             patch.object(update_helper.subprocess, 'run', side_effect=self.installer_run), \
             patch.object(update_helper.subprocess, 'Popen', side_effect=launch):
            with self.assertRaises(RuntimeError):
                update_helper.run_update(self.args)
        self.assertEqual(self.exe.read_text(), 'ancienne')
        self.assertEqual(self.settings.read_text(), 'mes donnees')
        self.assertEqual((next(self.root.glob('application.version-non-demarree-*')) / self.exe.name).read_text(), 'nouvelle')
        self.assertIn('--mise-a-jour-restauree', launched[-1])

    def test_wrong_installer_or_backup_failure_does_not_modify_app(self):
        self.args.sha256 = '0' * 64
        with self.assertRaises(ValueError):
            update_helper.run_update(self.args)
        self.args.sha256 = hashlib.sha256(b'setup').hexdigest()
        with patch.object(update_helper, 'wait_for_process'), \
             patch.object(update_helper.shutil, 'copytree', side_effect=OSError('pas d’espace')):
            with self.assertRaises(OSError):
                update_helper.run_update(self.args)
        self.assertEqual(self.exe.read_text(), 'ancienne')
        self.assertEqual(self.settings.read_text(), 'mes donnees')
