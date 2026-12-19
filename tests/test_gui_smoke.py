"""Contrôles simples de l'interface ; ignorés sans Tk ou affichage graphique."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

try:
    import tkinter as tk
    import yt_dlp  # noqa: F401
except ImportError:
    tk = None


def load_app():
    path = Path(__file__).resolve().parent.parent / 'MediaLoader.pyw'
    loader = importlib.machinery.SourceFileLoader('boitier_gui_test', str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


REQUIRE_GUI = os.environ.get('BOITIER_REQUIRE_GUI') == '1'


@unittest.skipUnless(tk or REQUIRE_GUI, 'Tkinter et yt-dlp nécessaires aux tests graphiques')
class GuiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if tk is None:
            raise RuntimeError('Tkinter et yt-dlp sont requis pour cette exécution')
        try:
            probe = tk.Tk()
        except tk.TclError as error:
            if REQUIRE_GUI:
                raise RuntimeError(f'Affichage graphique requis mais indisponible : {error}') from error
            raise unittest.SkipTest(f'Affichage graphique non disponible : {error}')
        probe.destroy()
        cls.module = load_app()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_config = self.module.CONFIG
        self.old_failed = self.module.CONFIG_READ_FAILED
        self.module.CONFIG = Path(self.temp.name) / 'reglages.json'
        self.module.CONFIG_READ_FAILED = False
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = self.module.App(self.root)
        self.root.update()

    def tearDown(self):
        self.root.destroy()
        self.module.CONFIG = self.old_config
        self.module.CONFIG_READ_FAILED = self.old_failed
        self.temp.cleanup()

    def test_title_and_theme_switch_are_saved(self):
        self.assertIn('BoitierMediaLoader', self.root.title())
        self.app.theme.set('Clair')
        self.app.change_theme()
        self.root.update()
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Clair'][0])
        self.assertEqual(self.module.read_settings(self.module.CONFIG)['theme'], 'Clair')
        self.app.theme.set('Sombre')
        self.app.change_theme()
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Sombre'][0])

    def test_audio_video_options(self):
        self.app.kind.set('audio')
        self.app.on_kind()
        self.assertEqual(tuple(self.app.q_box.cget('values')), tuple(self.module.MP3_KBPS))
        self.app.kind.set('video')
        self.app.on_kind()
        self.assertEqual(tuple(self.app.q_box.cget('values')), tuple(self.module.VIDEO_HEIGHTS))
        self.assertEqual(self.app.fmt.get(), 'MKV')
        self.assertEqual(list(self.module.AUDIO_FORMATS.values()), ['mp3'])

    def test_switching_modes_remembers_both_qualities(self):
        self.app.kind.set('audio')
        self.app.on_kind()
        self.app.quality.set('320')
        self.app.kind.set('video')
        self.app.on_kind()
        self.app.quality.set('720')
        self.app.kind.set('audio')
        self.app.on_kind()
        self.assertEqual(self.app.quality.get(), '320')
        self.app.kind.set('video')
        self.app.on_kind()
        self.assertEqual(self.app.quality.get(), '720')
        self.app.save_settings()
        saved = self.module.read_settings(self.module.CONFIG)
        self.assertEqual((saved['kbps'], saved['hauteur']), ('320', '720'))

    def test_log_remains_visible_when_window_is_resized(self):
        self.root.deiconify()
        for width, height in ((1000, 720), (860, 620)):
            with self.subTest(width=width, height=height):
                self.root.geometry(f'{width}x{height}')
                self.root.update()
                self.assertTrue(self.app.log.winfo_ismapped())
                self.assertGreater(self.app.log.winfo_height(), 30)
                self.assertLessEqual(self.app.log.winfo_rooty() + self.app.log.winfo_height(),
                                     self.root.winfo_rooty() + self.root.winfo_height())
                self.assertGreater(self.app.tree.winfo_height(), 20)

    def test_copy_log_copies_visible_diagnostic(self):
        from unittest.mock import patch
        self.app.write_log('Échec : exemple')
        with patch.object(self.root, 'clipboard_clear') as clear, \
             patch.object(self.root, 'clipboard_append') as append, \
             patch.object(self.module.messagebox, 'showinfo') as notice:
            self.app.copy_log()
        clear.assert_called_once()
        append.assert_called_once_with('Échec : exemple')
        notice.assert_called_once()

    def test_copy_log_clipboard_round_trip(self):
        from unittest.mock import patch
        self.app.write_log('Test journal : réussite')
        with patch.object(self.module.messagebox, 'showinfo'):
            self.app.copy_log()
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), 'Test journal : réussite')

    def test_copy_empty_log_explains_without_erasing_clipboard(self):
        from unittest.mock import patch
        with patch.object(self.root, 'clipboard_clear') as clear, \
             patch.object(self.module.messagebox, 'showinfo') as notice:
            self.app.copy_log()
        clear.assert_not_called()
        self.assertIn('vide', notice.call_args.args[0].lower())

    def test_successful_job_adds_a_log_entry(self):
        from unittest.mock import MagicMock, patch
        options = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        job = self.module.Job(7, 'https://example.test/media', options)
        downloader = MagicMock()
        downloader.__enter__.return_value = downloader
        downloader.download.return_value = 0
        downloader.existing_outputs = []
        with patch.object(self.module, 'build_ydl_options', return_value={}), \
             patch.object(self.module, 'create_downloader', return_value=downloader):
            self.app.run_job(job)
        messages = []
        while not self.app.q.empty():
            messages.append(self.app.q.get_nowait())
        self.assertIn(('log', 'Tâche 7 terminée : MP3 96 kbps.'), messages)
        self.assertTrue(any(m[0] == 'job' and m[2].get('kind') == 'ok' for m in messages))

    def test_parallel_limit_is_saved_and_starts_ten_workers(self):
        from unittest.mock import patch
        self.app.parallel.set(10)
        self.app.save_settings()
        self.assertEqual(self.module.read_settings(self.module.CONFIG)['simultanes'], 10)
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        with patch.object(self.module.threading, 'Thread') as thread:
            for index in range(11):
                self.app.add_job(f'https://example.test/{index}', opts)
            self.assertEqual(thread.call_count, 10)
            self.assertEqual(self.app.workers, 10)
        self.app.parallel.set(99)
        self.app.save_settings()
        self.assertEqual(self.app.parallel.get(), 10)

    def test_clean_and_remove_include_errors_without_touching_active_jobs(self):
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        for jid, kind in enumerate(('err', 'ok', 'cancel', 'run', 'wait'), 1):
            job = self.module.Job(jid, f'https://example.test/{jid}', opts)
            job.kind = kind
            self.app.jobs[jid] = job
            self.app.tree.insert('', 'end', iid=str(jid), values=self.app.row(job))
        self.app.tree.selection_set(('1', '4'))
        self.app.remove_selected()
        self.assertNotIn(1, self.app.jobs)
        self.assertIn(4, self.app.jobs)
        self.app.clean_done()
        self.assertEqual(set(self.app.jobs), {4, 5})

    def test_edit_context_menus_exist_for_entry_text_and_log(self):
        for widget in (self.app.links, self.app.folder_entry):
            self.assertTrue(widget.bind('<Button-3>'))
            self.assertEqual([widget.edit_menu.entrycget(i, 'label') for i in range(3)],
                             ['Couper', 'Copier', 'Coller'])
        self.assertEqual(self.app.log.edit_menu.entrycget(0, 'label'), 'Copier')
        self.assertEqual(self.app.log.edit_menu.index('end'), 0)

    def test_waiting_cancellation_is_not_marked_finished_immediately(self):
        job = self.module.Job(1, 'https://example.test/video', {'folder': self.temp.name})
        self.app.jobs[job.id] = job
        self.app.selected_jobs = lambda: [job]
        self.app.cancel_selected()
        self.assertTrue(job.cancel.is_set())
        self.assertEqual(job.kind, 'wait')
        message = self.app.q.get_nowait()
        self.assertEqual(message[2]['state'], 'Annulation demandée…')
        self.assertNotIn('kind', message[2])


if __name__ == '__main__':
    unittest.main()
