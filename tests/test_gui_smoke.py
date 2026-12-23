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

    def test_nunito_is_preferred_and_system_fonts_are_fallbacks(self):
        self.assertEqual(self.module.select_ui_font(['Arial', 'Segoe UI', 'Nunito']), 'Nunito')
        self.assertEqual(self.module.select_ui_font(['Arial', 'Segoe UI', 'Bariol']), 'Segoe UI')
        self.assertEqual(self.module.select_ui_font(['Arial', 'Bariol']), 'Arial')
        self.assertEqual(self.module.select_ui_font(['segoe ui']), 'segoe ui')

    def test_variants_and_search_are_functional(self):
        for theme in ('Sombre', 'Noir profond', 'Bleu minuit', 'Forêt sombre', 'Clair'):
            with self.subTest(theme=theme):
                self.app.set_theme(theme)
                self.assertEqual(self.root.cget('bg'), self.module.THEMES[theme][0])
                self.assertEqual(self.module.read_settings(self.module.CONFIG)['theme'], theme)
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        for jid, title, kind in ((1, 'Concert piano', 'ok'), (2, 'Tutoriel vidéo', 'err')):
            job = self.module.Job(jid, f'https://example.test/{jid}', opts)
            job.title, job.kind = title, kind
            self.app.jobs[jid] = job
            self.app.tree.insert('', 'end', iid=str(jid), values=self.app.row(job))
        self.app.search.set('PIANO')
        self.assertEqual(self.app.tree.get_children(), ('1',))
        self.app.categories.selection_set('err')
        self.app.on_category_selected()
        self.assertEqual(self.app.tree.get_children(), ())
        self.app.search.set('VIDEO')
        self.assertEqual(self.app.tree.get_children(), ())  # l'accent reste significatif
        self.app.search.set('vidéo')
        self.assertEqual(self.app.tree.get_children(), ('2',))
        self.app.search.set('')
        self.assertEqual(self.app.tree.get_children(), ('2',))

    def test_light_theme_can_be_chosen_from_button_and_combobox(self):
        self.root.deiconify()
        self.root.update()
        self.app.set_theme('Noir profond')
        self.app.variant_buttons['Clair'].invoke()
        self.root.update()
        self.assertEqual(self.app.theme.get(), 'Clair')
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Clair'][0])
        self.assertEqual(self.module.read_settings(self.module.CONFIG)['theme'], 'Clair')
        self.app.theme_box.current(list(self.module.THEMES).index('Sombre'))
        self.app.theme_box.event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Sombre'][0])
        self.app.theme_box.current(list(self.module.THEMES).index('Clair'))
        self.app.theme_box.event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Clair'][0])
        self.assertEqual(self.module.read_settings(self.module.CONFIG)['theme'], 'Clair')

    def test_column_lines_are_visible_even_on_empty_queue(self):
        self.root.deiconify()
        self.root.geometry('1200x760')
        self.root.update()
        self.app.render_progress()
        self.root.update()
        self.assertEqual(self.app.tree.get_children(), ())
        lines = self.app.column_separators
        self.assertEqual(len(lines), 6)
        visible = [line for line in lines if line.winfo_ismapped()]
        self.assertGreater(len(visible), 0)
        for line in visible:
            self.assertGreater(line.winfo_y(), 0)
            self.assertEqual(line.cget('background'), self.module.THEMES['Sombre'][3])
        self.app.set_theme('Clair')
        self.app.render_progress()
        self.root.update()
        self.assertTrue(all(line.cget('background') == self.module.THEMES['Clair'][3]
                            for line in lines if line.winfo_ismapped()))
        self.root.geometry('860x620')
        self.root.update()
        self.app.tree.xview_moveto(1)
        self.app.render_progress()
        self.root.update()
        self.assertTrue(any(line.winfo_ismapped() for line in lines))

    def test_horizontal_grid_in_empty_area_and_real_rows(self):
        self.root.deiconify()
        self.root.geometry('1200x760')
        self.root.update()
        self.app.render_progress()
        self.root.update()
        self.assertEqual(self.app.tree.get_children(), ())
        visible = [line for line in self.app.row_separators if line.winfo_ismapped()]
        self.assertGreater(len(visible), 3)
        top = self.app.table_heading_bottom(self.app.tree.winfo_height())
        row_height = int(self.module.ttk.Style(self.root).lookup('Treeview', 'rowheight'))
        positions = [line.winfo_y() for line in visible]
        self.assertGreaterEqual(positions[0], top)
        self.assertTrue(all(b - a == row_height for a, b in zip(positions, positions[1:])))
        self.assertTrue(all(line.cget('background') == self.module.THEMES['Sombre'][3] for line in visible))

        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        for jid in range(1, 26):
            job = self.module.Job(jid, f'https://example.test/{jid}', opts)
            job.kind, job.pct = 'run', jid
            self.app.jobs[jid] = job
            self.app.tree.insert('', 'end', iid=str(jid), values=self.app.row(job))
        self.root.update()
        self.app.render_progress()
        self.root.update()
        bbox = self.app.tree.bbox('1', 'numero')
        self.assertTrue(bbox)
        positions = [line.winfo_y() for line in self.app.row_separators if line.winfo_ismapped()]
        self.assertIn(bbox[1] + bbox[3] - 1, positions)
        line = next(line for line in self.app.row_separators
                    if line.winfo_ismapped() and line.winfo_y() == bbox[1] + bbox[3] - 1)
        line.event_generate('<Button-1>', x=10, y=0)
        line.event_generate('<ButtonRelease-1>', x=10, y=0)
        self.root.update()
        self.assertEqual(self.app.tree.selection(), ('1',))
        self.app.tree.yview_moveto(1)
        self.app.render_progress()
        self.root.update()
        self.assertLess(len(self.app.row_separators), len(self.app.jobs))
        self.app.set_theme('Clair')
        self.app.render_progress()
        self.root.update()
        self.assertTrue(all(line.cget('background') == self.module.THEMES['Clair'][3]
                            for line in self.app.row_separators if line.winfo_ismapped()))
        self.app.search.set('aucun résultat')
        self.app.render_progress()
        self.root.update()
        self.assertEqual(self.app.tree.get_children(), ())
        self.assertTrue(any(line.winfo_ismapped() for line in self.app.row_separators))

    def test_progress_bars_are_real_and_bounded_to_visible_rows(self):
        self.root.deiconify()
        self.root.geometry('1200x760')
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        for jid in range(1, 41):
            job = self.module.Job(jid, f'https://example.test/{jid}', opts)
            job.pct, job.kind = jid, 'run'
            self.app.jobs[jid] = job
            self.app.tree.insert('', 'end', iid=str(jid), values=self.app.row(job))
        self.root.update()
        self.app.render_progress()
        self.root.update()
        self.assertGreater(len(self.app.progress_canvases), 0)
        self.assertLess(len(self.app.progress_canvases), len(self.app.jobs))
        canvas = next(iter(self.app.progress_canvases.values()))
        self.assertGreaterEqual(len(canvas.find_all()), 2)
        self.assertTrue(self.app.row_separators)
        self.app.search.set('aucun résultat')
        self.app.render_progress()
        self.assertFalse(self.app.progress_canvases)

    def test_completion_alerts_and_transaction(self):
        from unittest.mock import patch
        self.app.folder.set(self.temp.name)
        self.app.open_settings()
        dialog = self.app.settings_dialog
        dialog.completion_sound.set(False)
        dialog.completion_popup.set(True)
        dialog.close()
        self.assertEqual(self.module.load_notification_options(self.app.config),
                         {'completion_sound': True, 'completion_popup': False})
        self.app.open_settings()
        dialog = self.app.settings_dialog
        dialog.completion_sound.set(False)
        dialog.completion_popup.set(True)
        dialog.save()
        self.assertEqual(self.module.read_settings(self.module.CONFIG)['completion_popup'], True)
        job = self.module.Job(1, 'https://example.test/video', {'folder': self.temp.name})
        self.app.jobs[1] = job
        self.app.all_done_notified = False
        with patch.object(self.root, 'bell') as bell, patch.object(self.app, 'show_completion_notice') as notice:
            self.app.refresh_status()
            notice.assert_not_called()
            job.kind = 'err'
            self.app.refresh_status()
            self.app.refresh_status()
            bell.assert_not_called()
            notice.assert_called_once()
        self.app.open_settings()
        self.assertFalse(self.app.settings_dialog.completion_sound.get())
        self.assertTrue(self.app.settings_dialog.completion_popup.get())
        self.app.settings_dialog.close()
        self.app.show_completion_notice()
        windows = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertTrue(any('File terminée' in w.title() for w in windows))
        for window in windows:
            window.destroy()

    def test_advanced_settings_transaction_and_snapshot(self):
        from unittest.mock import patch
        self.app.folder.set(self.temp.name)
        original = self.app.snapshot()
        self.app.open_settings()
        dialog = self.app.settings_dialog
        dialog.grouping.set('Sous-dossiers Audio et Videos')
        dialog.timeout.set('90')
        dialog.retries.set('3')
        dialog.fragments.set('4')
        with patch.object(self.module.messagebox, 'showerror') as error:
            dialog.fragments.set('9')
            dialog.save()
            error.assert_called_once()
        self.assertFalse(self.module.CONFIG.exists())
        self.assertEqual(self.app.snapshot()['timeout_seconds'], 30)
        dialog.fragments.set('4')
        dialog.save()
        self.assertIsNone(self.app.settings_dialog)
        self.assertEqual(self.app.config['folder_grouping'], 'type')
        self.assertEqual(self.app.snapshot()['timeout_seconds'], 90)
        self.assertEqual(original['timeout_seconds'], 30)
        self.app.open_settings()
        self.app.settings_dialog.timeout.set('40')
        self.app.settings_dialog.close()
        self.assertEqual(self.app.snapshot()['timeout_seconds'], 90)

    def test_settings_cancel_and_save_are_transactional(self):
        self.root.deiconify()
        self.app.folder.set(self.temp.name)
        self.app.open_settings()
        self.root.update()
        dialog = self.app.settings_dialog
        self.assertEqual(len(dialog.tabs.tabs()), 6)
        dialog.theme.set('Clair')
        dialog.parallel.set('7')
        dialog.close()
        self.assertEqual(self.app.theme.get(), 'Sombre')
        self.assertEqual(self.app.parallel.get(), 2)
        self.assertFalse(self.module.CONFIG.exists())
        self.app.open_settings()
        dialog = self.app.settings_dialog
        dialog.theme.set('Clair')
        dialog.parallel.set('7')
        dialog.save()
        self.root.update()
        self.assertIsNone(self.app.settings_dialog)
        self.assertEqual(self.app.theme.get(), 'Clair')
        self.assertEqual(self.app.parallel.get(), 7)
        self.assertEqual(self.app.folder.get(), self.temp.name)
        saved = self.module.read_settings(self.module.CONFIG)
        self.assertEqual((saved['theme'], saved['simultanes'], saved['dossier']),
                         ('Clair', 7, self.temp.name))
        self.app.open_settings()
        self.assertEqual(self.app.settings_dialog.parallel.get(), '7')
        self.app.settings_dialog.close()

    def test_invalid_or_failed_settings_leave_state_and_file_untouched(self):
        from unittest.mock import patch
        self.app.folder.set(self.temp.name)
        self.module.write_settings(self.module.CONFIG, {'theme': 'Sombre', 'simultanes': 2, 'secret': 'preserved'})
        original = self.module.CONFIG.read_bytes()
        with patch.object(self.module.messagebox, 'showerror') as error:
            for bad in ('0', '11', 'abc', '1.5'):
                self.assertFalse(self.app.apply_essential_settings('Clair', self.temp.name, bad, '', ''))
            self.assertFalse(self.app.apply_essential_settings('Clair', self.temp.name + '/missing', '2', '', ''))
            self.assertGreaterEqual(error.call_count, 5)
        self.assertEqual(self.module.CONFIG.read_bytes(), original)
        self.assertEqual(self.app.theme.get(), 'Sombre')
        with patch.object(self.module, 'write_settings', side_effect=OSError('disque inaccessible')), \
             patch.object(self.module.messagebox, 'showerror'):
            self.assertFalse(self.app.apply_essential_settings('Clair', self.temp.name, '3', '', ''))
        self.assertEqual(self.module.CONFIG.read_bytes(), original)
        self.assertEqual(self.app.theme.get(), 'Sombre')
        self.assertEqual(self.app.parallel.get(), 2)

    def test_concurrency_changes_wait_until_tasks_finish(self):
        from unittest.mock import patch
        self.app.folder.set(self.temp.name)
        job = self.module.Job(1, 'https://example.test/1', {'folder': self.temp.name})
        self.app.jobs[1] = job
        with patch.object(self.module.messagebox, 'showerror') as error:
            self.assertFalse(self.app.apply_essential_settings('Sombre', self.temp.name, '10', '', ''))
            self.assertIn('fin', error.call_args.args[1])
        self.assertFalse(self.module.CONFIG.exists())
        job.kind = 'ok'
        self.assertTrue(self.app.apply_essential_settings('Sombre', self.temp.name, '10', '', ''))
        self.assertEqual(self.app.config['simultanes'], 10)

    def test_ffmpeg_choice_is_validated_and_preferred(self):
        from unittest.mock import patch
        self.app.folder.set(self.temp.name)
        name = 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'
        custom = str(Path(self.temp.name) / name)
        with patch.object(self.module, 'check_ffmpeg', return_value=(False, 'invalide')), \
             patch.object(self.module.messagebox, 'showerror'):
            self.assertFalse(self.app.apply_essential_settings('Sombre', self.temp.name, '2', custom, ''))
        self.assertFalse(self.module.CONFIG.exists())
        with patch.object(self.module, 'check_ffmpeg', return_value=(True, '')) as check:
            self.assertTrue(self.app.apply_essential_settings('Sombre', self.temp.name, '2', custom, ''))
            self.app.ffmpeg = None
            self.assertEqual(self.app.find_ffmpeg(), custom)
            self.assertEqual(check.call_args.args[0], custom)
        self.assertEqual(self.app.config['ffmpeg'], self.temp.name)
        self.assertTrue(self.app.apply_essential_settings('Sombre', self.temp.name, '2', '', custom))
        self.assertNotIn('ffmpeg', self.app.config)

    def test_initial_queue_is_empty_and_add_panel_toggles(self):
        self.root.deiconify()
        self.root.update()
        self.assertEqual(self.app.tree.get_children(), ())
        self.assertFalse(self.app.composer.winfo_ismapped())
        self.app.toggle_composer()
        self.root.update()
        self.assertTrue(self.app.composer.winfo_ismapped())
        self.app.toggle_composer()
        self.root.update()
        self.assertFalse(self.app.composer.winfo_ismapped())

    def test_categories_filter_and_restore_jobs(self):
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        for jid, kind in ((1, 'wait'), (2, 'run'), (3, 'ok'), (4, 'err'), (5, 'cancel')):
            job = self.module.Job(jid, f'https://example.test/{jid}', opts)
            job.kind = kind
            self.app.jobs[jid] = job
            self.app.tree.insert('', 'end', iid=str(jid), values=self.app.row(job))
        self.app.refresh_categories()
        for category, expected in (('active', {'1', '2'}), ('ok', {'3'}),
                                   ('err', {'4'}), ('cancel', {'5'}),
                                   ('all', {'1', '2', '3', '4', '5'})):
            self.app.categories.selection_set(category)
            self.app.on_category_selected()
            self.assertEqual(set(self.app.tree.get_children()), expected)
        self.assertIn('(2)', self.app.categories.item('active', 'text'))
        self.assertIn('(1)', self.app.categories.item('ok', 'text'))

    def test_start_keeps_list_empty_until_download_and_closes_editor(self):
        from unittest.mock import patch
        self.app.toggle_composer()
        self.app.links.insert('1.0', 'https://example.test/video')
        self.app.folder.set(self.temp.name)
        self.assertEqual(self.app.tree.get_children(), ())
        with patch.object(self.app, 'find_ffmpeg', return_value=self.temp.name), \
             patch.object(self.module.threading, 'Thread'):
            self.app.start()
        self.assertEqual(len(self.app.jobs), 1)
        self.assertEqual(self.app.tree.get_children(), ('1',))
        self.assertFalse(self.app.composer.winfo_manager())

    def test_filtered_new_job_and_cleaning_hidden_tasks(self):
        from unittest.mock import patch
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        old = self.module.Job(1, 'https://example.test/old', opts)
        old.kind = 'ok'
        self.app.jobs[1] = old
        self.app.next_id = 2
        self.app.tree.insert('', 'end', iid='1', values=self.app.row(old))
        self.app.categories.selection_set('ok')
        self.app.on_category_selected()
        with patch.object(self.module.threading, 'Thread'):
            self.app.add_job('https://example.test/new', opts)
        self.assertEqual(self.app.tree.get_children(), ('1',))
        self.app.clean_done()
        self.assertEqual(self.app.tree.get_children(), ())
        self.app.categories.selection_set('all')
        self.app.on_category_selected()
        self.assertEqual(self.app.tree.get_children(), ('2',))

    def test_filtered_job_changes_category_without_being_lost(self):
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        job = self.module.Job(1, 'https://example.test/1', opts)
        self.app.jobs[1] = job
        self.app.tree.insert('', 'end', iid='1', values=self.app.row(job))
        self.app.categories.selection_set('ok')
        self.app.on_category_selected()
        self.assertEqual(self.app.tree.get_children(), ())
        self.app.post(job, state='Terminé', kind='ok')
        self.app.poll()
        self.assertEqual(self.app.tree.get_children(), ('1',))
        self.assertIn('(1)', self.app.categories.item('ok', 'text'))

    def test_title_and_theme_switch_are_saved(self):
        self.assertIn('Boitier Media Downloader', self.root.title())
        self.app.theme.set('Clair')
        self.app.change_theme()
        self.root.update()
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Clair'][0])
        self.assertEqual(self.app.links.cget('bg'), self.module.THEMES['Clair'][1])
        self.assertEqual(self.module.read_settings(self.module.CONFIG)['theme'], 'Clair')
        self.app.theme.set('Sombre')
        self.app.change_theme()
        self.assertEqual(self.root.cget('bg'), self.module.THEMES['Sombre'][0])
        self.assertEqual(self.app.links.cget('bg'), self.module.THEMES['Sombre'][1])

    def test_link_editor_counts_links_and_reports_unrecognised_text(self):
        self.assertEqual(self.app.links.cget('height'), 6)
        self.assertEqual(self.module.FONT[0], self.app.font_family)
        self.assertEqual(self.module.INPUT_FONT[0], self.app.font_family)
        self.assertTrue(self.app.links.bind('<<Modified>>'))
        self.app.links.insert('1.0', '\n'.join(f'https://example.test/{i}' for i in range(4)))
        self.root.update()
        self.assertEqual(self.app.link_count.get(), '4 liens détectés')
        self.app.links.insert('end', '\ninvalide')
        self.root.update()
        self.assertIn('1 élément(s) non reconnu(s)', self.app.link_count.get())
        self.app.links.delete('1.0', 'end')
        self.root.update()
        self.assertEqual(self.app.link_count.get(), 'Aucun lien détecté')

    def test_editor_uses_a_sans_serif_font_on_windows(self):
        import sys
        from tkinter import font
        actual = font.Font(root=self.root, font=self.app.links.cget('font')).actual('family')
        if sys.platform == 'win32':
            self.assertEqual(actual.casefold(), self.app.font_family.casefold())

    def test_many_links_enter_queue_even_when_parallelism_is_two(self):
        from unittest.mock import patch
        self.app.config['simultanes'] = 2
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        with patch.object(self.module.threading, 'Thread') as thread:
            for index in range(25):
                self.app.add_job(f'https://example.test/{index}', dict(opts))
        self.assertEqual(len(self.app.jobs), 25)
        self.assertEqual(self.app.pending.qsize(), 25)
        self.assertEqual(thread.call_count, 2)
        self.assertTrue(all(job.kind == 'wait' for job in self.app.jobs.values()))

    def test_paste_button_separates_existing_link_without_newline(self):
        from unittest.mock import patch
        self.app.links.insert('1.0', 'https://example.test/first')
        with patch.object(self.root, 'clipboard_get', return_value='https://example.test/second'):
            self.app.paste()
        urls, ignored = self.module.normalize_urls(self.app.links.get('1.0', 'end-1c'))
        self.assertEqual(urls, ['https://example.test/first', 'https://example.test/second'])
        self.assertEqual(ignored, [])
        self.root.update()
        self.assertEqual(self.app.link_count.get(), '2 liens détectés')

    def test_audio_video_options(self):
        self.app.kind.set('audio')
        self.app.on_kind()
        self.assertEqual(tuple(self.app.q_box.cget('values')), tuple(self.module.MP3_KBPS))
        self.app.kind.set('video')
        self.app.on_kind()
        self.assertEqual(tuple(self.app.q_box.cget('values')), tuple(self.module.VIDEO_HEIGHTS))
        self.assertEqual(self.app.fmt.get(), 'MKV')
        self.assertEqual(tuple(self.app.fmt_box.cget('values')), ('MKV', 'MP4'))
        self.assertEqual(str(self.app.fmt_box.cget('state')), 'readonly')
        self.assertEqual(list(self.module.AUDIO_FORMATS.values()), ['mp3'])
        self.assertFalse(self.app.compact_video.get())
        self.assertNotIn('disabled', self.app.compact_check.state())
        self.app.compact_video.set(True)
        self.assertTrue(self.app.snapshot()['compact_video'])
        self.app.kind.set('audio')
        self.app.on_kind()
        self.assertFalse(self.app.snapshot()['compact_video'])
        self.assertIn('disabled', self.app.compact_check.state())

    def test_compact_video_warning_can_be_declined(self):
        from unittest.mock import patch
        self.app.compact_video.set(True)
        with patch.object(self.module.messagebox, 'askyesno', return_value=False):
            self.app.confirm_compact_video()
        self.assertFalse(self.app.compact_video.get())
        self.app.compact_video.set(True)
        with patch.object(self.module.messagebox, 'askyesno', return_value=True):
            self.app.confirm_compact_video()
        self.assertTrue(self.app.compact_video.get())

    def test_switching_modes_remembers_both_qualities(self):
        self.app.kind.set('audio')
        self.app.on_kind()
        self.app.quality.set('320')
        self.app.kind.set('video')
        self.app.on_kind()
        self.app.quality.set('720')
        self.app.fmt.set('MP4')
        self.app.kind.set('audio')
        self.app.on_kind()
        self.assertEqual(self.app.quality.get(), '320')
        self.app.kind.set('video')
        self.app.on_kind()
        self.assertEqual(self.app.quality.get(), '720')
        self.assertEqual(self.app.fmt.get(), 'MP4')
        self.assertEqual(self.app.snapshot()['video_format'], 'mp4')
        self.app.save_settings()
        saved = self.module.read_settings(self.module.CONFIG)
        self.assertEqual((saved['kbps'], saved['hauteur']), ('320', '720'))
        self.assertEqual(saved['format_video'], 'MP4')

    def test_queue_controls_follow_selection_and_state(self):
        from unittest.mock import patch
        self.assertIn('disabled', self.app.retry_button.state())
        self.assertIn('disabled', self.app.remove_button.state())
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        for jid, kind in ((1, 'err'), (2, 'run'), (3, 'cancel')):
            job = self.module.Job(jid, f'https://example.test/{jid}', opts)
            job.kind = kind
            self.app.jobs[jid] = job
            self.app.tree.insert('', 'end', iid=str(jid), values=self.app.row(job))
        self.assertEqual(self.app.row(self.app.jobs[1])[0], '1')
        self.app.tree.selection_set('1')
        self.app.update_queue_controls()
        self.assertNotIn('disabled', self.app.retry_button.state())
        self.assertNotIn('disabled', self.app.remove_button.state())
        self.assertIn('disabled', self.app.cancel_button.state())
        with patch.object(self.app, 'add_job') as add:
            self.app.retry_selected()
        add.assert_called_once_with(self.app.jobs[1].url, opts)
        self.app.refresh_status()
        for label in ('en cours', 'en erreur', 'annulé(s)'):
            self.assertIn(label, self.app.status.get())
        self.app.remove_selected()
        self.assertNotIn('en erreur', self.app.status.get())
        self.app.tree.selection_set('2')
        self.app.update_queue_controls()
        self.assertNotIn('disabled', self.app.cancel_button.state())
        self.assertIn('disabled', self.app.retry_button.state())
        self.assertIn('disabled', self.app.remove_button.state())

    def test_progress_display_includes_full_percentage(self):
        self.assertIn('100 %', self.module.bar_text(100))
        self.assertLess(len(self.module.bar_text(100)), 12)
        self.assertEqual(self.module.bar_text(None), '')

    def test_log_remains_visible_when_window_is_resized(self):
        self.root.deiconify()
        self.app.toggle_composer()
        for width, height in ((1000, 720), (860, 620)):
            with self.subTest(width=width, height=height):
                self.root.geometry(f'{width}x{height}')
                self.root.update()
                self.assertTrue(self.app.links.winfo_ismapped())
                self.assertGreater(self.app.links.winfo_height(), 60)
                self.assertTrue(self.app.link_scroll.winfo_ismapped())
                self.assertTrue(self.app.log.winfo_ismapped())
                self.assertGreater(self.app.log.winfo_height(), 30)
                self.assertLessEqual(self.app.log.winfo_rooty() + self.app.log.winfo_height(),
                                     self.root.winfo_rooty() + self.root.winfo_height())
                self.assertGreater(self.app.tree.winfo_height(), 20)
                for button in (self.app.cancel_button, self.app.retry_button, self.app.remove_button,
                               self.app.clean_button, self.app.upd):
                    self.assertTrue(button.winfo_ismapped())
                    self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                         self.root.winfo_rootx() + self.root.winfo_width())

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

    def test_import_link_file_appends_without_starting_or_destroying_content(self):
        from unittest.mock import patch
        source = Path(self.temp.name) / 'liens.txt'
        source.write_text('https://example.test/deux\nhttps://example.test/trois', encoding='utf-8-sig')
        self.app.links.insert('1.0', 'https://example.test/un')
        with patch.object(self.module.filedialog, 'askopenfilename', return_value=str(source)):
            self.app.import_link_file()
        self.root.update()
        urls, ignored = self.module.normalize_urls(self.app.links.get('1.0', 'end-1c'))
        self.assertEqual(urls, ['https://example.test/un', 'https://example.test/deux', 'https://example.test/trois'])
        self.assertEqual(ignored, [])
        self.assertEqual(self.app.jobs, {})
        self.assertEqual(self.app.link_count.get(), '3 liens détectés')
        previous = self.app.links.get('1.0', 'end-1c')
        source.write_bytes(b'\xffinvalid\x00')
        with patch.object(self.module.filedialog, 'askopenfilename', return_value=str(source)), \
             patch.object(self.module.messagebox, 'showerror') as notice:
            self.app.import_link_file()
        notice.assert_called_once()
        self.assertEqual(self.app.links.get('1.0', 'end-1c'), previous)
        with patch.object(self.module.filedialog, 'askopenfilename', return_value=''):
            self.app.import_link_file()
        self.assertEqual(self.app.links.get('1.0', 'end-1c'), previous)

    def test_task_file_and_folder_open_only_validated_output(self):
        from unittest.mock import patch
        base = Path(self.temp.name)
        playlist = base / 'playlist'
        playlist.mkdir()
        media = playlist / 'result.mp3'
        media.write_bytes(b'media')
        options = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        job = self.module.Job(1, 'https://example.test', options)
        job.kind, job.output_paths = 'ok', [str(media)]
        self.app.selected_jobs = lambda: [job]
        with patch.object(self.app, 'open_local_path') as opened:
            self.app.open_task_file()
            opened.assert_called_once_with(str(media.resolve()))
            opened.reset_mock()
            self.app.open_task_folder()
            opened.assert_called_once_with(str(playlist.resolve()))
        job.output_paths = [str(media), str(media)]
        with patch.object(self.app, 'open_local_path') as opened, \
             patch.object(self.module.messagebox, 'showinfo'):
            self.app.open_task_file()
            opened.assert_not_called()
            self.app.open_task_folder()
            opened.assert_called_once_with(self.temp.name)
        outside = base.parent / ('external-' + base.name + '.mp3')
        outside.write_bytes(b'outside')
        self.addCleanup(outside.unlink, missing_ok=True)
        job.output_paths = [str(outside)]
        with patch.object(self.app, 'open_local_path') as opened, \
             patch.object(self.module.messagebox, 'showinfo'):
            self.app.open_task_file()
            opened.assert_not_called()
        job.output_paths = [str(media)]
        media.unlink()
        with patch.object(self.app, 'open_local_path') as opened, \
             patch.object(self.module.messagebox, 'showinfo'):
            self.app.open_task_file()
            opened.assert_not_called()

    def test_context_menu_uses_selected_task_state(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        self.root.deiconify()
        self.root.geometry('1200x760')
        opts = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        job = self.module.Job(1, 'https://example.test/1', opts)
        job.kind, job.output_paths = 'ok', [str(Path(self.temp.name) / 'result.mp3')]
        self.app.jobs[1] = job
        self.app.tree.insert('', 'end', iid='1', values=self.app.row(job))
        self.root.update()
        y = self.app.tree.bbox('1', 'numero')[1] + 5
        with patch.object(self.app.menu, 'tk_popup'), patch.object(self.app.menu, 'grab_release'):
            self.app.context_menu(SimpleNamespace(y=y, x_root=10, y_root=10))
            self.assertEqual(self.app.menu.entrycget('Ouvrir le fichier', 'state'), 'normal')
            self.assertEqual(self.app.menu.entrycget('Voir l’erreur', 'state'), 'disabled')
            job.kind = 'err'
            self.app.context_menu(SimpleNamespace(y=y, x_root=10, y_root=10))
            self.assertEqual(self.app.menu.entrycget('Ouvrir le fichier', 'state'), 'disabled')
            self.assertEqual(self.app.menu.entrycget('Voir l’erreur', 'state'), 'normal')

    def test_task_error_is_specific_bounded_and_redacted(self):
        from unittest.mock import MagicMock, patch
        options = {'kind': 'audio', 'audio': 'mp3', 'kbps': '96', 'folder': self.temp.name}
        job = self.module.Job(1, 'https://example.test/media', options)
        hooks = {}
        def build(opts, progress, postprocess, logger, qjs, deno):
            hooks['logger'] = logger
            return {}
        def download(urls):
            hooks['logger'].error('échec https://example.test/private?token=secret')
            raise RuntimeError('HTTP Error 403 token=autresecret')
        downloader = MagicMock()
        downloader.__enter__.return_value = downloader
        downloader.download.side_effect = download
        with patch.object(self.module, 'build_ydl_options', side_effect=build), \
             patch.object(self.module, 'create_downloader', return_value=downloader):
            self.app.run_job(job)
        fields = []
        while not self.app.q.empty():
            event = self.app.q.get_nowait()
            if event[0] == 'job':
                fields.append(event[2])
        failure = next(x for x in fields if x.get('kind') == 'err')
        self.assertIn('403', failure['error_detail'])
        self.assertNotIn('secret', failure['error_detail'])
        self.assertLessEqual(len(failure['error_detail']), 10200)
        job.kind, job.error_detail = 'err', failure['error_detail']
        self.app.selected_jobs = lambda: [job]
        self.root.deiconify()
        window = self.app.show_task_error()
        self.root.update()
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        texts = [widget for widget in descendants(window) if isinstance(widget, tk.Text)]
        self.assertEqual(len(texts), 1)
        self.assertIn('403', texts[0].get('1.0', 'end'))
        self.assertNotIn('secret', texts[0].get('1.0', 'end'))
        window.destroy()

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

    def test_job_logs_stages_once_and_attaches_failure_to_task(self):
        from unittest.mock import MagicMock, patch
        options = {'kind': 'video', 'audio': 'mp3', 'kbps': '96', 'height': '720', 'folder': self.temp.name}
        job = self.module.Job(3, 'https://example.test/media', options)
        hooks = {}
        def build(opts, progress, postprocess, logger, qjs, deno):
            hooks.update(progress=progress, postprocess=postprocess)
            return {}
        def download(urls):
            hooks['progress']({'status': 'downloading'})
            hooks['progress']({'status': 'downloading'})
            hooks['postprocess']({'status': 'started', 'postprocessor': 'Merger'})
            hooks['postprocess']({'status': 'started', 'postprocessor': 'Merger'})
            raise RuntimeError('Connection closed abruptly')
        downloader = MagicMock()
        downloader.__enter__.return_value = downloader
        downloader.download.side_effect = download
        with patch.object(self.module, 'build_ydl_options', side_effect=build), \
             patch.object(self.module, 'create_downloader', return_value=downloader):
            self.app.run_job(job)
        entries = []
        while not self.app.q.empty():
            msg = self.app.q.get_nowait()
            if msg[0] == 'log':
                entries.append(msg[1])
        self.assertEqual(sum('téléchargement.' in entry for entry in entries), 1)
        self.assertEqual(sum('Fusion vidéo+audio' in entry for entry in entries), 1)
        self.assertTrue(any('Tâche 3' in entry and 'Connexion interrompue' in entry for entry in entries))

    def test_clear_log_confirmation_preserves_other_state(self):
        from unittest.mock import patch
        self.app.write_log('Message')
        self.app.links.insert('1.0', 'texte conservé')
        with patch.object(self.module.messagebox, 'askyesno', return_value=False):
            self.app.clear_log()
        self.assertIn('Message', self.app.log.get('1.0', 'end'))
        with patch.object(self.module.messagebox, 'askyesno', return_value=True):
            self.app.clear_log()
        self.assertEqual(self.app.log.get('1.0', 'end-1c'), '')
        self.assertEqual(self.app.links.get('1.0', 'end-1c'), 'texte conservé')

    def test_log_redacts_and_limits_before_copy(self):
        from unittest.mock import patch
        self.app.write_log('url https://example.test/private?token=secret')
        self.assertNotIn('secret', self.app.log.get('1.0', 'end'))
        self.app.write_log('long ' * 30000)
        content = self.app.log.get('1.0', 'end-1c')
        self.assertLessEqual(len(content), 100000)
        self.assertIn('limite de taille atteinte', content)
        with patch.object(self.root, 'clipboard_clear'), \
             patch.object(self.root, 'clipboard_append') as append, \
             patch.object(self.module.messagebox, 'showinfo'):
            self.app.copy_log()
        self.assertNotIn('secret', append.call_args.args[0])

    def test_useful_error_hints(self):
        self.assertIn('reconnu', self.module.error_hint('ERROR: Unsupported URL'))
        self.assertIn('Connexion', self.module.error_hint('Connection closed abruptly'))
        self.assertIn('HTTP 403', self.module.error_hint('unable to download video data: HTTP Error 403: Forbidden'))
        self.assertIn('résolution', self.module.error_hint('Requested format is not available'))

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
