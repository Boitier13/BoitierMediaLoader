"""Diagnostic hors réseau pour la version Windows empaquetée, utilisé en CI."""
import functools
import http.server
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import traceback


def run_selftest(report, app_class, app_dir):
    try:
        import tkinter as tk
        import yt_dlp
        import curl_cffi
        import yt_dlp_ejs
        from yt_dlp.extractor import gen_extractors
        from app_version import APP_NAME
        from media_downloader import create_downloader
        from media_engine import build_ydl_options
        from media_tools import bundled_ffmpeg, check_ffmpeg

        ffmpeg = bundled_ffmpeg()
        assert ffmpeg and check_ffmpeg(ffmpeg)[0], 'FFmpeg intégré indisponible'
        deno = Path(app_dir) / 'deno.exe'
        assert deno.is_file(), 'Deno intégré absent'
        subprocess.run([str(deno), '--version'], check=True, capture_output=True, timeout=20,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        assert any(e.suitable('https://www.youtube.com/watch?v=BaW_jenozKc')
                   for e in gen_extractors()), 'Extracteur YouTube absent'
        # Contrôle de la bibliothèque Tk et construction réelle de l'interface.
        root = tk.Tk()
        root.withdraw()
        app = app_class(root)
        assert app.font_family.casefold() == 'nunito', 'Police Nunito intégrée indisponible'
        assert APP_NAME in root.title(), 'Nom de la fenêtre incorrect'
        icon = Path(getattr(sys, '_MEIPASS', app_dir)) / 'assets' / 'icon' / 'boitier.ico'
        assert icon.is_file(), 'Icône intégrée absente'
        root.iconbitmap(default=str(icon))  # Vérifie que Tk sait charger l’icône intégrée.
        root.update_idletasks()
        root.destroy()
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            source = base / 'source'
            source.mkdir()
            dest = base / 'resultat'
            dest.mkdir()
            subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi',
                            '-i', 'sine=frequency=440:duration=1', str(source / 'son.wav')],
                           check=True, capture_output=True, creationflags=flags)
            handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(source))
            server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                settings = dict(kind='audio', audio='mp3', kbps='96', height='144', playlist=False,
                                thumb=False, turbo=False, aria2c=None, cookies='Aucun',
                                folder=str(dest), ffmpeg=ffmpeg)
                class Logger:
                    def debug(self, message): pass
                    def warning(self, message): pass
                    def error(self, message): pass
                options = build_ydl_options(settings, lambda _: None, lambda _: None, Logger(), deno=deno)
                with create_downloader(options) as ydl:
                    assert ydl.download([f'http://127.0.0.1:{server.server_port}/son.wav']) == 0
                assert len(list(dest.glob('*.mp3'))) == 1, 'Conversion MP3 absente'
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
        Path(report).write_text('OK : interface, FFmpeg, Deno, extracteurs et conversion MP3.\n', encoding='utf-8')
        return 0
    except Exception:
        Path(report).write_text(traceback.format_exc(), encoding='utf-8')
        return 1
