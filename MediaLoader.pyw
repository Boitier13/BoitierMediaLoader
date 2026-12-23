# -*- coding: utf-8 -*-
"""
MediaLoader - telechargeur audio / video (yt-dlp + ffmpeg).
YouTube, Odysee, Rumble, Telegram (posts publics), liens directs et ~1800 autres sites.
"""
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
# PyInstaller sans console peut laisser ces flux à None ; yt-dlp les utilise.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from media_engine import build_ydl_options
from media_jobs import has_active_duplicate
from media_log import append_bounded_log, redact_log
from media_selections import SelectionState
from media_urls import is_rumble_url, normalize_urls, read_link_file
from media_tools import bundled_ffmpeg, check_ffmpeg
from media_destination import grouped_destination, prepare_destination, validated_media_output
from media_options import (GROUPING_LABELS, load_grouping, load_network_options,
                           load_notification_options, validate_network_options)
from media_config import config_path, load_config as read_settings, save_config as write_settings
from app_version import APP_NAME, VERSION
from media_update import check_release, download_update

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled
    from media_downloader import create_downloader
except ImportError:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror("Installation manquante",
                         "yt-dlp n'est pas installé.\nDouble-cliquez d'abord sur INSTALLER.bat.")
    raise SystemExit

APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG = config_path(APP_DIR, getattr(sys, "frozen", False))
CONFIG_READ_FAILED = False

# ----------------------------------------------------------------- reglages
AUDIO_FORMATS = {
    "MP3 (compatible partout)": "mp3",
}
MP3_KBPS = ["32", "48", "64", "96", "128", "160", "192", "256", "320"]
VIDEO_HEIGHTS = ["144", "240", "360", "480", "720"]
BROWSERS = ["Aucun", "Firefox", "Edge", "Chrome", "Brave"]
ANSI = re.compile(r"\x1b\[[0-9;]*m")

BG, PANEL, PANEL2, BORDER = "#141c24", "#1c2832", "#263642", "#354554"
FG, MUTED = "#e8eaed", "#98a1b0"
ACCENT, OK, ERR = "#3db8f2", "#47be80", "#eb716e"
FONT = ("Segoe UI", 10)
INPUT_FONT = ("Segoe UI", 11)

THEMES = {
    # fond, surface, surface relevée, bordure, texte, texte secondaire, succès, erreur
    "Sombre": ("#141c24", "#1c2832", "#263642", "#354554", "#edf2f7", "#a5b2bd", "#49c17e", "#ee7774"),
    "Noir profond": ("#080b0f", "#11171d", "#1d2730", "#34404c", "#f0f3f6", "#a5b0ba", "#49c17e", "#ee7774"),
    "Bleu minuit": ("#101a2a", "#19283b", "#24374d", "#344a62", "#edf3fa", "#a9b9ca", "#51c38c", "#f0807c"),
    "Forêt sombre": ("#101d1a", "#192b27", "#263c36", "#3a5148", "#edf4f0", "#a8bdb2", "#55c78b", "#ef8278"),
    "Clair": ("#edf2f6", "#ffffff", "#e3eaf0", "#cbd7df", "#1a2a36", "#536b7b", "#167b4c", "#ad3838"),
}


def register_bundled_fonts():
    """Charge Nunito pour le seul processus Windows, sans installation système."""
    if os.name != "nt":
        return
    try:
        import ctypes
        base = Path(getattr(sys, "_MEIPASS", APP_DIR)) / "assets" / "fonts"
        for filename in ("Nunito-Regular.ttf", "Nunito-Bold.ttf"):
            path = base / filename
            if path.is_file():
                ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, None)
    except (AttributeError, OSError):
        pass


register_bundled_fonts()


def select_ui_font(families):
    """Nunito en priorité, puis Segoe UI et Arial en repli."""
    available = {family.casefold(): family for family in families}
    return available.get('nunito', available.get('segoe ui', available.get('arial', 'Arial')))


def c_theme(value):
    return value if value in THEMES else "Sombre"


def error_hint(message):
    text = message.lower()
    if "impersonate target" in text and "not available" in text:
        return "Compatibilité navigateur indisponible : relancez INSTALLER.bat puis redémarrez."
    if "http error 403" in text and "rumble" in text:
        return "Rumble refuse l’accès (403). Vérifiez le lien dans votre navigateur et réessayez."
    if "http error 403" in text or "403 forbidden" in text:
        return ("Le serveur a refusé cette requête (HTTP 403). Vérifiez la lecture dans le navigateur, "
                "puis réessayez individuellement ; consultez le détail si l'erreur persiste.")
    if "unsupported url" in text:
        return "Ce lien n'est pas reconnu par yt-dlp ; vérifiez l'adresse ou essayez un lien pris en charge."
    if any(term in text for term in ("connection closed abruptly", "connection reset", "connection timed out", "timed out")):
        return "Connexion interrompue ou expirée : vérifiez le réseau puis réessayez."
    if "requested format" in text or "format is not available" in text:
        return "Aucun format admissible ou résolution inconnue : essayez un plafond plus élevé ou un autre lien."
    if "ffmpeg" in text or "ffprobe" in text:
        return "Vérifiez l’installation de FFmpeg et ffprobe, puis réessayez."
    if "cookie" in text or "sign in" in text or "login" in text:
        return "Vérifiez l’accès au contenu et, si nécessaire, les cookies du navigateur choisi."
    return "Vérifiez le lien, la connexion et la version de yt-dlp ; consultez le détail ci-dessus."


def load_config():
    global CONFIG_READ_FAILED
    try:
        return read_settings(CONFIG)
    except (OSError, ValueError, UnicodeError) as error:
        CONFIG_READ_FAILED = True
        messagebox.showwarning("Réglages", f"Impossible de lire les réglages : {error}\n"
                               "Les valeurs par défaut seront utilisées sans écraser le fichier. "
                               "Corrigez ou déplacez reglages.json avant de relancer.")
        return {}


def save_config(data):
    if CONFIG_READ_FAILED:
        return
    try:
        write_settings(CONFIG, data)
    except OSError as error:
        messagebox.showwarning("Réglages", f"Impossible d’enregistrer les réglages : {error}\n"
                               "Vérifiez les permissions du dossier du logiciel.")



def human_speed(value):
    if not value:
        return ""
    for unit in ("o/s", "Ko/s", "Mo/s"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "o/s" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} Go/s"


def human_eta(seconds):
    if seconds is None:
        return ""
    seconds = int(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600}h{seconds % 3600 // 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"


def bar_text(pct):
    if pct is None:
        return ""
    pct = max(0, min(100, pct))
    full = int(pct / 20)
    return "█" * full + "░" * (5 - full) + f" {pct:.0f} %"


def format_label(o):
    if o["kind"] == "audio":
        return {"mp3": f"MP3 {o['kbps']} kbps", "m4a": "M4A", "best": "Audio original"}[o["audio"]]
    suffix = " compact" if o.get("compact_video") else (" ou ?" if o.get("allow_unknown_height") else "")
    return f"{o.get('video_format', 'mkv').upper()} ≤{o['height']}p{suffix}"


# ------------------------------------------------------------ moteur yt-dlp
class Cancelled(DownloadCancelled):
    pass


class JobLogger:
    def __init__(self, post_log, on_error=None):
        self.post_log = post_log
        self.on_error = on_error

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        self.post_log("Avertissement : " + ANSI.sub("", msg))

    def error(self, msg):
        clean = ANSI.sub("", str(msg))
        self.post_log(clean)
        if self.on_error:
            self.on_error(clean)


class Job:
    def __init__(self, jid, url, opts):
        self.id = jid
        self.url = url
        self.opts = opts
        self.title = url
        self.pct = None
        self.speed = ""
        self.eta = ""
        self.state = "En attente"
        self.kind = "wait"          # wait / run / ok / err / cancel
        self.output_paths = []
        self.error_detail = ""
        self.cancel = threading.Event()


# -------------------------------------------------------- réglages essentiels
class SettingsDialog:
    """Édition temporaire : Annuler ne modifie ni l'application ni le fichier."""
    def __init__(self, app):
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.window.title(f"Réglages — {APP_NAME}")
        self.window.transient(app.root)
        self.window.geometry("650x440")
        self.window.minsize(580, 390)
        self.window.configure(bg=BG)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _: self.close())
        self.theme = tk.StringVar(value=app.theme.get())
        self.folder = tk.StringVar(value=app.folder.get())
        try:
            count = app.parallel.get()
        except (tk.TclError, ValueError):
            count = 2
        self.parallel = tk.StringVar(value=str(count))
        self.grouping = tk.StringVar(value=GROUPING_LABELS[load_grouping(app.config)])
        network = load_network_options(app.config)
        self.timeout = tk.StringVar(value=str(network['timeout_seconds']))
        self.retries = tk.StringVar(value=str(network['download_retries']))
        self.fragments = tk.StringVar(value=str(network['fragment_workers']))
        notifications = load_notification_options(app.config)
        self.completion_sound = tk.BooleanVar(value=notifications["completion_sound"])
        self.completion_popup = tk.BooleanVar(value=notifications["completion_popup"])
        directory = app.config.get("ffmpeg", "")
        filename = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        self.ffmpeg = tk.StringVar(value=str(Path(directory) / filename) if directory else "")
        self.initial_ffmpeg = self.ffmpeg.get()

        outer = ttk.Frame(self.window, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Réglages", style="Title.TLabel").pack(anchor="w", pady=(0, 10))
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        appearance = ttk.Frame(self.tabs, padding=18)
        downloads = ttk.Frame(self.tabs, padding=18)
        files = ttk.Frame(self.tabs, padding=18)
        network = ttk.Frame(self.tabs, padding=18)
        alerts = ttk.Frame(self.tabs, padding=18)
        tools = ttk.Frame(self.tabs, padding=18)
        self.tabs.add(appearance, text="Apparence")
        self.tabs.add(downloads, text="Téléchargements")
        self.tabs.add(files, text="Fichiers")
        self.tabs.add(network, text="Réseau")
        self.tabs.add(alerts, text="Alertes")
        self.tabs.add(tools, text="Outils")

        ttk.Label(appearance, text="Thème de l’interface").pack(anchor="w", pady=(0, 6))
        ttk.Combobox(appearance, textvariable=self.theme, values=tuple(THEMES),
                     state="readonly", width=30).pack(anchor="w")
        ttk.Label(appearance, text="La police Nunito et les séparateurs restent actifs. Le thème peut aussi être changé depuis l’écran principal.",
                  style="Muted.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(14, 0))

        ttk.Label(downloads, text="Dossier de destination par défaut").pack(anchor="w", pady=(0, 6))
        path_row = ttk.Frame(downloads)
        path_row.pack(fill="x")
        folder_entry = ttk.Entry(path_row, textvariable=self.folder)
        folder_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        app.bind_edit_menu(folder_entry)
        ttk.Button(path_row, text="Choisir…", command=self.choose_folder).pack(side="right")
        ttk.Label(downloads, text="Téléchargements simultanés (1 à 10)").pack(anchor="w", pady=(18, 6))
        ttk.Spinbox(downloads, from_=1, to=10, textvariable=self.parallel, width=6).pack(anchor="w")
        ttk.Label(downloads, text="La file peut contenir davantage de liens. Modifiez cette limite lorsque toutes les tâches sont terminées.",
                  style="Muted.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(12, 0))

        ttk.Label(files, text="Classement des nouveaux téléchargements").pack(anchor="w", pady=(0, 6))
        ttk.Combobox(files, textvariable=self.grouping, values=tuple(GROUPING_LABELS.values()),
                     state="readonly", width=32).pack(anchor="w")
        ttk.Label(files, text="Le classement est facultatif. Les fichiers existants ne sont ni déplacés ni écrasés. Les tâches déjà en file conservent leur destination.",
                  style="Muted.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(14, 0))
        for label, variable, low, high in (("Délai réseau en secondes", self.timeout, 5, 300),
                                           ("Nouvelles tentatives de transfert / fragment", self.retries, 0, 20),
                                           ("Fragments simultanés par téléchargement", self.fragments, 1, 8)):
            row = ttk.Frame(network)
            row.pack(fill="x", pady=(0, 8))
            ttk.Label(row, text=label).pack(side="left")
            ttk.Spinbox(row, from_=low, to=high, textvariable=variable, width=7).pack(side="right")
        ttk.Label(network, text="Ces paramètres s’appliquent aux nouvelles tâches. Le nombre de fragments ne garantit pas une accélération et peut augmenter le trafic.",
                  style="Muted.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(5, 0))

        ttk.Label(alerts, text="Lorsque toute la file est terminée").pack(anchor="w", pady=(0, 10))
        ttk.Checkbutton(alerts, text="Émettre un son", variable=self.completion_sound).pack(anchor="w", pady=4)
        ttk.Checkbutton(alerts, text="Afficher une fenêtre temporaire", variable=self.completion_popup).pack(anchor="w", pady=4)
        ttk.Label(alerts, text="La file peut contenir des réussites, des erreurs ou des annulations. La fenêtre est propre à l’application, pas une notification Windows. Les réglages s’appliquent immédiatement.",
                  style="Muted.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(14, 0))

        ttk.Label(tools, text="FFmpeg : exécutable personnalisé (facultatif)").pack(anchor="w", pady=(0, 6))
        tool_row = ttk.Frame(tools)
        tool_row.pack(fill="x")
        ffmpeg_entry = ttk.Entry(tool_row, textvariable=self.ffmpeg)
        ffmpeg_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        app.bind_edit_menu(ffmpeg_entry)
        ttk.Button(tool_row, text="Choisir…", command=self.choose_ffmpeg).pack(side="right")
        ttk.Button(tools, text="Utiliser la détection automatique", command=lambda: self.ffmpeg.set("")).pack(anchor="w", pady=(8, 0))
        ttk.Label(tools, text=f"yt-dlp : {yt_dlp.version.__version__}").pack(anchor="w", pady=(16, 0))
        info = ("La version installée met yt-dlp à jour avec l’application. "
                "Utilisez le bouton de mise à jour dans la fenêtre principale."
                if getattr(sys, "frozen", False) else
                "La version depuis les sources utilise yt-dlp de son environnement Python. "
                "Utilisez le bouton de mise à jour dans la fenêtre principale.")
        ttk.Label(tools, text=info, style="Muted.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(8, 0))

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Enregistrer", style="Accent.TButton", command=self.save).pack(side="right")
        ttk.Button(actions, text="Annuler", command=self.close).pack(side="right", padx=(0, 8))
        self.window.grab_set()

    def choose_folder(self):
        selected = filedialog.askdirectory(parent=self.window, initialdir=self.folder.get() or None)
        if selected:
            self.folder.set(selected)

    def choose_ffmpeg(self):
        filename = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        selected = filedialog.askopenfilename(parent=self.window,
                                              filetypes=[("FFmpeg", filename), ("Tous les fichiers", "*")])
        if selected:
            self.ffmpeg.set(selected)

    def save(self):
        if self.app.apply_essential_settings(self.theme.get(), self.folder.get(),
                                             self.parallel.get(), self.ffmpeg.get(),
                                             self.initial_ffmpeg,
                                             grouping_label=self.grouping.get(),
                                             network_options={'timeout_seconds': self.timeout.get(),
                                                              'download_retries': self.retries.get(),
                                                              'fragment_workers': self.fragments.get()},
                                             notification_options={'completion_sound': self.completion_sound.get(),
                                                                   'completion_popup': self.completion_popup.get()}):
            self.close()

    def close(self):
        self.window.destroy()
        self.app.settings_dialog = None


# ------------------------------------------------------------------ interface
class App:
    def __init__(self, root):
        global FONT, INPUT_FONT
        self.root = root
        self.font_family = select_ui_font(tkfont.families(root))
        FONT = (self.font_family, 10)
        INPUT_FONT = (self.font_family, 11)
        self.queue_filter = 'all'
        self.q = queue.Queue()
        self.storage_q = queue.Queue()
        self.config = load_config()
        self.jobs = {}
        self.progress_canvases = {}
        self.row_separators = []
        self.column_separators = []
        self.next_id = 1
        self.pending = queue.Queue()
        self.lock = threading.Lock()
        self.workers = 0
        self.updating = False
        self.restart_required = False
        self.app_update_busy = False
        self.app_update_ready = None
        self.app_update_state = CONFIG.parent / "mises-a-jour"
        self.app_update_enabled = (os.name == "nt" and getattr(sys, "frozen", False)
                                   and (APP_DIR / "unins000.exe").is_file()
                                   and (APP_DIR / "BoitierUpdate.exe").is_file())
        self.ffmpeg = None
        self.aria2c = self.find_tool("aria2c")
        self.qjs = APP_DIR / "qjs.exe" if (APP_DIR / "qjs.exe").exists() else None
        self.deno = APP_DIR / "deno.exe" if (APP_DIR / "deno.exe").exists() else None
        self.all_done_notified = True
        self.settings_dialog = None

        root.title(f"{APP_NAME}  -  yt-dlp {yt_dlp.version.__version__}")
        if os.name == "nt":
            try:
                icon = Path(getattr(sys, "_MEIPASS", APP_DIR)) / "assets" / "icon" / "boitier.ico"
                root.iconbitmap(default=str(icon))
            except (tk.TclError, OSError):
                pass  # Le programme reste utilisable si la ressource manque.
        root.geometry("1200x760")
        root.minsize(860, 620)
        self.theme = tk.StringVar(value=c_theme(self.config.get("theme")))
        self.applied_theme = self.theme.get()
        self.setup_style()
        self.build_ui()
        self.theme.trace_add("write", self.on_theme_variable_changed)
        root.bind("<Configure>", self.on_window_resize, add="+")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(120, self.poll)
        root.after(250, self.render_progress)
        root.after(500, self.poll_storage)
        if self.app_update_enabled:
            self.upd.config(text="Mise à jour de l’application", command=self.install_app_update)
            root.after(12000, self.check_app_update)

    # ---------- style
    def setup_style(self):
        global BG, PANEL, PANEL2, BORDER, FG, MUTED, OK, ERR
        BG, PANEL, PANEL2, BORDER, FG, MUTED, OK, ERR = THEMES[self.theme.get()]
        r = self.root
        r.configure(bg=BG)
        r.option_add("*TCombobox*Listbox.background", PANEL2)
        r.option_add("*TCombobox*Listbox.foreground", FG)
        r.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        r.option_add("*TCombobox*Listbox.font", FONT)
        st = ttk.Style(r)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL2, font=FONT,
                     bordercolor=BORDER, lightcolor=PANEL, darkcolor=PANEL, troughcolor=PANEL)
        st.configure("TFrame", background=BG)
        st.configure("Card.TFrame", background=PANEL)
        st.configure("Raised.TFrame", background=PANEL2)
        st.configure("Badge.TLabel", background=PANEL2, foreground=MUTED,
                     font=(self.font_family, 9), padding=(8, 3))
        st.configure("SideTitle.TLabel", background=PANEL, foreground=MUTED,
                     font=(self.font_family, 9, "bold"))
        st.configure("Storage.TLabel", background=PANEL2, foreground=FG,
                     font=(self.font_family, 9), padding=(10, 5))
        side_bg = "#dcecf6" if self.theme.get() == "Clair" else "#243c4c"
        side_fg = "#17658c" if self.theme.get() == "Clair" else "#8ad7f8"
        st.configure("LinkSide.TFrame", background=side_bg)
        st.configure("LinkEyebrow.TLabel", background=side_bg, foreground=side_fg, font=(self.font_family, 9, "bold"))
        st.configure("LinkTitle.TLabel", background=side_bg, foreground=FG, font=(self.font_family, 14, "bold"))
        st.configure("LinkHint.TLabel", background=side_bg, foreground=FG, font=(self.font_family, 9))
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Card.TLabel", background=PANEL, foreground=FG)
        st.configure("CardTitle.TLabel", background=PANEL, foreground=FG, font=(self.font_family, 12, "bold"))
        st.configure("CardHint.TLabel", background=PANEL, foreground=MUTED, font=(self.font_family, 9))
        st.configure("Muted.TLabel", background=BG, foreground=MUTED)
        st.configure("Title.TLabel", background=BG, font=(self.font_family, 20, "bold"))
        st.configure("TButton", padding=(9, 6), background=PANEL2, foreground=FG, borderwidth=0, focuscolor=PANEL2)
        st.map("TButton", background=[("active", BORDER), ("disabled", PANEL)],
               foreground=[("disabled", MUTED)])
        st.configure("Accent.TButton", background=ACCENT, foreground="#08202c",
                     font=(self.font_family, 11, "bold"), padding=(18, 6))
        st.map("Accent.TButton", background=[("active", "#6dcdf7"), ("disabled", PANEL2)])
        st.configure("TCheckbutton", background=PANEL, foreground=FG, focuscolor=PANEL)
        st.map("TCheckbutton", background=[("active", PANEL)], foreground=[("disabled", MUTED)])
        st.configure("TRadiobutton", background=PANEL, foreground=FG, focuscolor=PANEL)
        st.map("TRadiobutton", background=[("active", PANEL)])
        st.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=FG,
                     arrowcolor=FG, padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", PANEL2), ("disabled", PANEL)],
               foreground=[("disabled", MUTED)], selectbackground=[("readonly", PANEL2)],
               selectforeground=[("readonly", FG)])
        st.configure("TEntry", fieldbackground=PANEL2, foreground=FG, padding=5)
        st.configure("TSpinbox", fieldbackground=PANEL2, foreground=FG, arrowcolor=FG, padding=4)
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                     font=FONT, rowheight=36, borderwidth=0)
        st.map("Treeview", background=[("selected", "#3a5364" if self.theme.get() != "Clair" else "#c9e2f0")],
               foreground=[("selected", FG)])
        st.configure("Treeview.Heading", background=PANEL2, foreground=MUTED, relief="flat",
                     font=(self.font_family, 9, "bold"), padding=6)
        st.map("Treeview.Heading", background=[("active", PANEL2)])
        st.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=PANEL, arrowcolor=FG, borderwidth=0)

    def make_text(self, parent, height):
        return tk.Text(parent, height=height, bg=PANEL2, fg=FG, insertbackground=FG, relief="flat",
                       font=FONT, highlightthickness=1, highlightbackground=BORDER,
                       highlightcolor=ACCENT, padx=8, pady=6, wrap="word")

    def bind_edit_menu(self, widget, readonly=False):
        """Menu sur chaque champ sans modifier le contenu lors du clic droit."""
        menu = tk.Menu(self.root, tearoff=0, font=FONT)
        actions = (("Copier", "<<Copy>>"),) if readonly else (
            ("Couper", "<<Cut>>"), ("Copier", "<<Copy>>"), ("Coller", "<<Paste>>"))
        for label, event in actions:
            def invoke(sequence=event):
                widget.focus_set()
                widget.event_generate(sequence)
            menu.add_command(label=label, command=invoke)
        def show(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return "break"
        widget.bind("<Button-3>", show)
        widget.edit_menu = menu

    # ---------- construction
    def build_ui(self):
        c = self.config
        outer = ttk.Frame(self.root, padding=(14, 10))
        outer.pack(fill="both", expand=True)

        # Sélecteur rapide : de véritables variantes, sans modifier le contenu.
        variants = ttk.Frame(outer)
        self.variants = variants
        variants.pack(fill="x", pady=(0, 8))
        ttk.Label(variants, text="VARIANTES SOMBRES", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self.variant_buttons = {}
        for label, theme in (("●  Noir profond", "Noir profond"), ("●  Bleu minuit", "Bleu minuit"),
                             ("●  Charcoal / Graphite", "Sombre"), ("●  Forêt sombre", "Forêt sombre"),
                             ("☀  Clair", "Clair")):
            button = ttk.Button(variants, text=label, command=lambda value=theme: self.set_theme(value),
                                style="VariantActive.TButton" if self.theme.get() == theme else "Variant.TButton")
            button.pack(side="left", padx=(0, 3))
            self.variant_buttons[theme] = button

        head = ttk.Frame(outer)
        self.head = head
        head.pack(fill="x", pady=(0, 8))
        self.settings_button = ttk.Button(head, text="⚙ Réglages", command=self.open_settings)
        self.settings_button.pack(side="right", padx=(8, 0))
        self.theme_box = ttk.Combobox(head, textvariable=self.theme, values=tuple(THEMES),
                                      state="readonly", width=16)
        self.theme_box.pack(side="right")
        ttk.Label(head, text="Thème :", style="Muted.TLabel").pack(side="right", padx=6)
        ttk.Label(head, text="↓", style="Logo.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(head, text=APP_NAME, style="Title.TLabel").pack(side="left")
        for source in ("YouTube", "Odysee", "Rumble", "Telegram", "Liens directs"):
            ttk.Label(head, text=source, style="Badge.TLabel").pack(side="left", padx=(6, 0), pady=(5, 0))

        ttk.Separator(outer).pack(fill="x", pady=(0, 7))
        toolbar = ttk.Frame(outer)
        toolbar.pack(fill="x", pady=(0, 8))
        self.search = tk.StringVar(value="")
        self.search_entry = ttk.Entry(toolbar, textvariable=self.search, width=16)
        self.search_entry.pack(side="right", padx=(5, 0))
        self.bind_edit_menu(self.search_entry)
        ttk.Label(toolbar, text="⌕", style="Muted.TLabel").pack(side="right")
        self.add_button = ttk.Button(toolbar, text="＋ Ajouter des liens", style="Accent.TButton", command=self.toggle_composer)
        self.add_button.pack(side="left", padx=(0, 4))
        self.cancel_button = ttk.Button(toolbar, text="Annuler", command=self.cancel_selected)
        self.cancel_button.pack(side="left", padx=(0, 4))
        self.cancel_all_button = ttk.Button(toolbar, text="Tout arrêter", command=self.cancel_all)
        self.cancel_all_button.pack(side="left", padx=(0, 4))
        self.retry_button = ttk.Button(toolbar, text="Réessayer", command=self.retry_selected)
        self.retry_button.pack(side="left", padx=(0, 4))
        self.remove_button = ttk.Button(toolbar, text="Retirer", command=self.remove_selected)
        self.remove_button.pack(side="left", padx=(0, 4))
        self.clean_button = ttk.Button(toolbar, text="Nettoyer", command=self.clean_done)
        self.clean_button.pack(side="left", padx=(0, 4))
        ttk.Button(toolbar, text="Dossier", command=self.open_folder).pack(side="left")

        # L'éditeur s'ouvre à la demande, la liste reste vide avant lancement.
        self.composer = ttk.Frame(outer)
        card = ttk.Frame(self.composer, style="Card.TFrame", padding=6)
        card.pack(fill="x", pady=(4, 4))
        side = ttk.Frame(card, style="LinkSide.TFrame", padding=8, width=190)
        side.pack(side="left", fill="y", padx=(0, 10))
        side.pack_propagate(False)
        ttk.Label(side, text="01   /   LIENS", style="LinkEyebrow.TLabel").pack(anchor="w")
        ttk.Label(side, text="Vos liens", style="LinkTitle.TLabel", justify="left").pack(anchor="w", pady=(7, 3))
        ttk.Label(side, text="Un lien par ligne.",
                  style="LinkHint.TLabel", wraplength=165, justify="left").pack(anchor="w")
        self.link_count = tk.StringVar(value="Aucun lien détecté")
        ttk.Label(side, textvariable=self.link_count, style="LinkEyebrow.TLabel",
                  wraplength=165, justify="left").pack(anchor="w", pady=(8, 0))
        editor = ttk.Frame(card, style="Card.TFrame")
        editor.pack(side="left", fill="both", expand=True)
        top = ttk.Frame(editor, style="Card.TFrame")
        top.pack(fill="x", pady=(0, 5))
        ttk.Label(top, text="Collez vos liens ici", style="CardTitle.TLabel").pack(side="left")
        ttk.Button(top, text="Tout effacer", command=lambda: self.links.delete("1.0", "end")).pack(side="right")
        ttk.Button(top, text="Coller des liens", command=self.paste).pack(side="right", padx=(0, 6))
        ttk.Button(top, text="Importer .txt", command=self.import_link_file).pack(side="right", padx=(0, 6))
        link_box = ttk.Frame(editor, style="Card.TFrame")
        link_box.pack(fill="x")
        self.links = self.make_text(link_box, 6)
        self.links.configure(bg=PANEL, font=INPUT_FONT, padx=12, pady=8, spacing1=2, spacing3=2, undo=True)
        self.link_scroll = ttk.Scrollbar(link_box, orient="vertical", command=self.links.yview)
        self.link_scroll.pack(side="right", fill="y", padx=(4, 0))
        self.links.pack(side="left", fill="both", expand=True)
        self.links.configure(yscrollcommand=self.link_scroll.set)
        self.bind_edit_menu(self.links)
        self.links.bind("<<Modified>>", self.on_links_modified)
        self.links.edit_modified(False)

        # carte options
        opt = ttk.Frame(self.composer, style="Card.TFrame", padding=5)
        opt.pack(fill="x", pady=(0, 4))
        self.kind = tk.StringVar(value=c.get("type", "audio"))
        self.fmt = tk.StringVar()
        self.quality = tk.StringVar()
        self.selections = SelectionState(c, AUDIO_FORMATS, MP3_KBPS, VIDEO_HEIGHTS)
        self.display_kind = None
        self.playlist = tk.BooleanVar(value=c.get("playlist", False))
        self.thumb = tk.BooleanVar(value=c.get("miniature", False))
        self.turbo = tk.BooleanVar(value=c.get("turbo", False) and bool(self.aria2c))
        self.allow_unknown_height = tk.BooleanVar(value=c.get("allow_unknown_height", False))
        self.compact_video = tk.BooleanVar(value=c.get("compact_video", False))
        self.parallel = tk.IntVar(value=c.get("simultanes", 2))
        self.cookies = tk.StringVar(value=c.get("cookies", "Aucun"))
        self.folder = tk.StringVar(value=c.get("dossier", str(Path.home() / "Music")))

        r1 = ttk.Frame(opt, style="Card.TFrame")
        r1.pack(fill="x")
        ttk.Radiobutton(r1, text="Audio", value="audio", variable=self.kind,
                        command=self.on_kind).pack(side="left")
        ttk.Radiobutton(r1, text="Vidéo", value="video", variable=self.kind,
                        command=self.on_kind).pack(side="left", padx=(12, 24))
        ttk.Label(r1, text="Format", style="Card.TLabel").pack(side="left")
        self.fmt_box = ttk.Combobox(r1, textvariable=self.fmt, state="readonly", width=30)
        self.fmt_box.pack(side="left", padx=(6, 18))
        self.fmt_box.bind("<<ComboboxSelected>>", lambda e: self.on_format())
        self.q_label = ttk.Label(r1, text="Débit (kbps)", style="Card.TLabel")
        self.q_label.pack(side="left")
        self.q_box = ttk.Combobox(r1, textvariable=self.quality, state="readonly", width=8)
        self.q_box.pack(side="left", padx=6)

        r2 = ttk.Frame(opt, style="Card.TFrame")
        r2.pack(fill="x", pady=(4, 0))
        ttk.Label(r2, text="Enregistrer dans", style="Card.TLabel").pack(side="left")
        self.folder_entry = ttk.Entry(r2, textvariable=self.folder)
        self.folder_entry.pack(side="left", fill="x", expand=True, padx=8)
        self.bind_edit_menu(self.folder_entry)
        ttk.Button(r2, text="Choisir…", command=self.choose_folder).pack(side="left")

        r3 = ttk.Frame(opt, style="Card.TFrame")
        r3.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(r3, text="Playlist complète", variable=self.playlist).pack(side="left")
        self.thumb_check = ttk.Checkbutton(r3, text="Pochette dans le MP3", variable=self.thumb)
        self.thumb_check.pack(side="left", padx=14)
        turbo = ttk.Checkbutton(r3, text="Mode turbo (aria2c)", variable=self.turbo)
        turbo.pack(side="left")
        if not self.aria2c:
            turbo.state(["disabled"])
        ttk.Label(r3, text="Simultanés", style="Card.TLabel").pack(side="right")
        ttk.Spinbox(r3, from_=1, to=10, width=3, textvariable=self.parallel).pack(side="right", padx=(0, 6))
        ttk.Combobox(r3, textvariable=self.cookies, values=BROWSERS, state="readonly",
                     width=9).pack(side="right", padx=(0, 18))
        ttk.Label(r3, text="Cookies du navigateur", style="Card.TLabel").pack(side="right", padx=(0, 6))

        r4 = ttk.Frame(opt, style="Card.TFrame")
        r4.pack(fill="x", pady=(4, 0))
        self.unknown_check = ttk.Checkbutton(
            r4, text="Résolution inconnue autorisée (peut dépasser)",
            variable=self.allow_unknown_height)
        self.unknown_check.pack(side="left")
        self.compact_check = ttk.Checkbutton(
            r4, text="Réduire la vidéo (espace temporaire requis)", variable=self.compact_video,
            command=self.confirm_compact_video)
        self.compact_check.pack(side="left", padx=(16, 0))

        self.go = ttk.Button(self.composer, text="TÉLÉCHARGER", style="Accent.TButton", command=self.start)
        self.go.pack(fill="x", pady=(0, 4))

        # Barre latérale de filtres réels et liste vide au démarrage.
        self.main_area = ttk.Frame(outer)
        self.main_area.pack(fill="both", expand=True)
        sidebar = ttk.Frame(self.main_area, style="Card.TFrame", padding=(8, 8), width=180)
        sidebar.pack(side="left", fill="y", padx=(0, 8))
        sidebar.pack_propagate(False)
        ttk.Label(sidebar, text="TÉLÉCHARGEMENTS", style="SideTitle.TLabel").pack(anchor="w", pady=(0, 8))
        self.storage_text = tk.StringVar(value="Espace disque : vérification…")
        storage = ttk.Frame(sidebar, style="Raised.TFrame", padding=5)
        storage.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(storage, text="◫  STOCKAGE", style="Storage.TLabel").pack(anchor="w")
        ttk.Label(storage, textvariable=self.storage_text, style="Storage.TLabel", wraplength=150).pack(anchor="w")
        self.categories = ttk.Treeview(sidebar, show="tree", selectmode="browse", height=6)
        for key, label in (("all", "Tous"), ("active", "En cours / attente"),
                           ("ok", "Terminés"), ("err", "Échecs"), ("cancel", "Annulés")):
            self.categories.insert("", "end", iid=key, text=label, tags=(key,))
        self.categories.pack(fill="both", expand=True)
        for key, color in (("all", ACCENT), ("active", ACCENT), ("ok", OK), ("err", ERR), ("cancel", MUTED)):
            self.categories.tag_configure(key, foreground=color)
        self.categories.selection_set("all")
        self.categories.bind("<<TreeviewSelect>>", self.on_category_selected)
        box = ttk.Frame(self.main_area)
        box.pack(side="left", fill="both", expand=True)
        cols = ("numero", "titre", "format", "progress", "speed", "eta", "state")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", selectmode="extended")
        for col, text, width, anchor in (("numero", "N°", 40, "center"),
                                         ("titre", "Titre / lien", 340, "w"), ("format", "Format", 110, "w"),
                                         ("progress", "Progression", 150, "w"), ("speed", "Vitesse", 90, "e"),
                                         ("eta", "Reste", 60, "e"), ("state", "État", 130, "w")):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "titre"))
        hsb = ttk.Scrollbar(box, orient="horizontal", command=self.tree.xview)
        hsb.pack(side="bottom", fill="x")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set, xscrollcommand=hsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.tag_configure("even", background=PANEL)
        self.tree.tag_configure("odd", background=BG)
        self.tree.tag_configure("ok", foreground=OK)
        self.tree.tag_configure("err", foreground=ERR)
        self.tree.tag_configure("cancel", foreground=MUTED)
        self.tree.bind("<Button-3>", self.context_menu)
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.update_queue_controls())
        self.menu = tk.Menu(self.root, tearoff=0, bg=PANEL2, fg=FG, activebackground=ACCENT, bd=0, font=FONT)
        for label, cmd in (("Ouvrir le fichier", self.open_task_file),
                           ("Ouvrir le dossier de la tâche", self.open_task_folder),
                           ("Voir l’erreur", self.show_task_error),
                           ("Copier le lien", self.copy_link), ("Copier le titre", self.copy_title),
                           ("Annuler", self.cancel_selected), ("Réessayer", self.retry_selected),
                           ("Retirer de la liste", self.remove_selected)):
            self.menu.add_command(label=label, command=cmd)

        # Réserver d'abord la place du pied de page : la file absorbe le reste.
        footer = ttk.Frame(outer)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        self.status = tk.StringVar(value="Prêt.")
        status_row = ttk.Frame(footer)
        status_row.pack(fill="x", pady=(0, 2))
        ttk.Label(status_row, textvariable=self.status, style="Muted.TLabel").pack(side="left")
        ttk.Button(status_row, text="Copier le journal", command=self.copy_log).pack(side="right")
        ttk.Button(status_row, text="Effacer le journal", command=self.clear_log).pack(side="right", padx=4)
        self.upd = ttk.Button(status_row, text="Mettre à jour yt-dlp", command=self.update_ytdlp)
        self.upd.pack(side="right")
        self.log = self.make_text(footer, 2)
        self.log.pack(fill="x")
        self.log.config(state="disabled")
        self.bind_edit_menu(self.log, readonly=True)
        # Le pied est réservé avant que la liste ne prenne l'espace restant.
        self.main_area.pack_forget()
        self.main_area.pack(fill="both", expand=True)

        self.search.trace_add("write", lambda *_: self.apply_queue_filter())
        self.on_kind(first=True)
        self.refresh_storage()
        self.refresh_categories()
        self.update_queue_controls()

    def render_progress(self):
        """Dessine les barres visibles sans créer un widget par tâche de la file."""
        visible = set()
        if self.tree.winfo_ismapped():
            width, height = self.tree.winfo_width(), self.tree.winfo_height()
            self.render_column_separators(width, height)
            first = next((self.tree.identify_row(y) for y in range(15, min(85, height))
                          if self.tree.identify_row(y)), "")
            iid = first
            while iid:
                bbox = self.tree.bbox(iid, "progress")
                if not bbox:
                    break
                x, y, w, h = bbox
                if y >= height:
                    break
                job = self.jobs.get(int(iid))
                if job and x >= 0 and x + w <= width and y >= 0:
                    visible.add(iid)
                    canvas = self.progress_canvases.get(iid)
                    if canvas is None:
                        canvas = tk.Canvas(self.tree, highlightthickness=0, bd=0, takefocus=False)
                        self.progress_canvases[iid] = canvas
                        def clicked(event, item=iid):
                            pos = self.tree.bbox(item, "progress")
                            if pos:
                                self.tree.event_generate("<Button-1>", x=pos[0] + event.x,
                                                         y=pos[1] + event.y, state=event.state)
                            self.tree.focus_set()
                            return "break"
                        def menu(event, item=iid):
                            if item not in self.tree.selection():
                                self.tree.selection_set(item)
                            self.menu.tk_popup(event.x_root, event.y_root)
                            return "break"
                        canvas.bind("<Button-1>", clicked)
                        canvas.bind("<Button-3>", menu)
                        canvas.bind("<MouseWheel>", lambda e: self.tree.yview_scroll(-int(e.delta / 120), "units"))
                    selected = iid in self.tree.selection()
                    background = ("#c9e2f0" if self.theme.get() == "Clair" else "#3a5364") if selected else (BG if job.id % 2 else PANEL)
                    canvas.configure(bg=background, width=w, height=h)
                    canvas.delete("all")
                    if job.pct is not None:
                        pct = max(0, min(100, job.pct))
                        color = OK if job.kind == "ok" else ERR if job.kind == "err" else MUTED if job.kind == "cancel" else ACCENT
                        bar_width = max(10, w - 62)
                        canvas.create_rectangle(6, h//2 - 3, 6 + bar_width, h//2 + 3, fill=BORDER, outline="")
                        if pct:
                            canvas.create_rectangle(6, h//2 - 3, 6 + bar_width * pct / 100, h//2 + 3, fill=color, outline="")
                        canvas.create_text(w - 5, h//2, text=f"{pct:.0f} %", anchor="e", fill=color, font=(self.font_family, 9))
                    elif job.kind == "wait":
                        canvas.create_text(6, h//2, text="En attente", anchor="w", fill="#b77c29" if self.theme.get() == "Clair" else "#eab166", font=(self.font_family, 9))
                    canvas.place(x=x, y=y, width=w, height=max(1, h - 1))
                iid = self.tree.next(iid)
        for iid in set(self.progress_canvases) - visible:
            self.progress_canvases.pop(iid).destroy()
        if self.tree.winfo_ismapped():
            self.render_row_separators(width, height)
        for separator in self.column_separators:
            separator.lift()
        self.root.after(250, self.render_progress)

    def make_grid_separator(self):
        """Trait décoratif qui transmet les interactions au tableau."""
        line = tk.Frame(self.tree, bd=0, takefocus=False)
        def forward(event, sequence):
            self.tree.event_generate(sequence, x=line.winfo_x() + event.x,
                                     y=line.winfo_y() + event.y, state=event.state,
                                     rootx=event.x_root, rooty=event.y_root)
            return "break"
        line.bind("<Button-1>", lambda event: forward(event, "<Button-1>"))
        line.bind("<ButtonRelease-1>", lambda event: forward(event, "<ButtonRelease-1>"))
        line.bind("<Button-3>", lambda event: forward(event, "<Button-3>"))
        line.bind("<MouseWheel>", lambda event: self.tree.yview_scroll(-int(event.delta / 120), "units"))
        return line

    def table_heading_bottom(self, height):
        # Les traits ne doivent pas masquer les poignées de redimensionnement.
        heading_rows = [y for y in range(min(height, 100))
                        if self.tree.identify_region(2, y) in ("heading", "separator")]
        return heading_rows[-1] + 1 if heading_rows else min(28, height)

    def render_row_separators(self, width, height):
        """Quadrille aussi l'espace vide, sans ajouter de fausses tâches."""
        top = self.table_heading_bottom(height)
        row_height = max(1, int(ttk.Style(self.root).lookup("Treeview", "rowheight") or 36))
        first = next((self.tree.identify_row(y) for y in range(top, min(top + row_height, height))
                      if self.tree.identify_row(y)), "")
        bbox = self.tree.bbox(first, "numero") if first else ()
        anchor = bbox[1] if bbox else top
        y = anchor + row_height - 1
        while y < top:
            y += row_height
        index = 0
        while y < height - 1:
            if index == len(self.row_separators):
                self.row_separators.append(self.make_grid_separator())
            line = self.row_separators[index]
            line.configure(bg=BORDER)
            line.place(x=0, y=y, width=width, height=1)
            line.lift()
            y += row_height
            index += 1
        for line in self.row_separators[index:]:
            line.place_forget()

    def render_column_separators(self, width, height):
        """Sépare les colonnes même lorsque la file est vide et lors du défilement."""
        columns = tuple(self.tree.cget("columns"))
        while len(self.column_separators) < len(columns) - 1:
            self.column_separators.append(self.make_grid_separator())
        widths = [int(self.tree.column(column, "width")) for column in columns]
        offset = round(self.tree.xview()[0] * sum(widths))
        top = self.table_heading_bottom(height)
        x = -offset
        for index, separator in enumerate(self.column_separators):
            if index >= len(widths) - 1:
                separator.place_forget()
                continue
            x += widths[index]
            if 1 <= x < width - 1 and top < height:
                separator.configure(bg=BORDER)
                separator.place(x=x, y=top, width=1, height=height - top)
            else:
                separator.place_forget()

    def on_window_resize(self, event):
        if event.widget is self.root and event.height > 100:
            # Le menu Thème reste accessible lorsque les raccourcis sont masqués.
            if event.height < 680 and self.variants.winfo_manager():
                self.variants.pack_forget()
            elif event.height >= 680 and not self.variants.winfo_manager():
                self.variants.pack(fill="x", pady=(0, 8), before=self.head)
            # Laisser de la place à la liste et au journal sur les petits écrans.
            height = 3 if event.height < 680 else 6
            if int(self.links.cget("height")) != height:
                self.links.configure(height=height)

    def toggle_composer(self):
        if self.composer.winfo_manager():
            self.composer.pack_forget()
            self.add_button.configure(text="＋ Ajouter des liens")
        else:
            self.composer.pack(fill="x", before=self.main_area)
            self.add_button.configure(text="− Fermer la saisie")
            self.links.focus_set()

    def on_theme_variable_changed(self, *_):
        # Sur Windows, appliquer après la fermeture de la liste déroulante :
        # réinitialiser les styles pendant la sélection peut la perturber.
        self.root.after_idle(self.apply_selected_theme)

    def apply_selected_theme(self):
        if self.theme.get() in THEMES and self.theme.get() != self.applied_theme:
            self.change_theme()

    def set_theme(self, value):
        self.theme.set(value)
        self.change_theme()

    def refresh_storage(self):
        # L'accès à un lecteur réseau peut être lent : ne jamais bloquer Tk.
        folder = self.folder.get()
        def work():
            try:
                free = shutil.disk_usage(folder).free
                text = f"{free / (1024 ** 3):.1f} Go disponibles"
            except (OSError, ValueError):
                text = "Espace indisponible"
            self.storage_q.put((folder, text))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(60000, self.refresh_storage)

    def poll_storage(self):
        try:
            while True:
                folder, text = self.storage_q.get_nowait()
                if folder == self.folder.get():
                    self.storage_text.set(text)
        except queue.Empty:
            pass
        self.root.after(500, self.poll_storage)

    def on_category_selected(self, event=None):
        selection = self.categories.selection()
        if selection:
            self.queue_filter = selection[0]
            self.apply_queue_filter()

    def refresh_categories(self):
        totals = {key: 0 for key in ('all', 'active', 'ok', 'err', 'cancel')}
        totals['all'] = len(self.jobs)
        for job in self.jobs.values():
            key = 'active' if job.kind in ('wait', 'run') else job.kind
            if key in totals and key != 'all':
                totals[key] += 1
        for key, label in (("all", "Tous"), ("active", "En cours / attente"),
                           ("ok", "Terminés"), ("err", "Échecs"), ("cancel", "Annulés")):
            self.categories.item(key, text=f"{dict(all='↻', active='◷', ok='✓', err='△', cancel='⊗')[key]}  {label}  ({totals[key]})")

    def apply_queue_filter(self):
        visible_items = set(self.tree.get_children(''))
        for job in self.jobs.values():
            item = str(job.id)
            if not self.tree.exists(item):
                continue
            category_match = (self.queue_filter == 'all' or
                              (self.queue_filter == 'active' and job.kind in ('wait', 'run')) or
                              self.queue_filter == job.kind)
            query = self.search.get().strip().casefold()
            matches = category_match and (not query or query in job.title.casefold() or query in job.url.casefold())
            visible = item in visible_items
            if matches and not visible:
                self.tree.reattach(item, '', 'end')
            elif not matches and visible:
                self.tree.detach(item)
        self.update_queue_controls()

    # ---------- options dependantes
    def change_theme(self, event=None, persist=True):
        self.setup_style()
        for theme, button in self.variant_buttons.items():
            button.configure(style="VariantActive.TButton" if self.theme.get() == theme else "Variant.TButton")
        for widget, background in ((self.links, PANEL), (self.log, PANEL2)):
            widget.configure(bg=background, fg=FG, insertbackground=FG,
                             highlightbackground=BORDER)
        self.menu.configure(bg=PANEL2, fg=FG)
        for key, color in (("all", ACCENT), ("active", ACCENT), ("ok", OK), ("err", ERR), ("cancel", MUTED)):
            self.categories.tag_configure(key, foreground=color)
        self.tree.tag_configure("even", background=PANEL)
        self.tree.tag_configure("odd", background=BG)
        self.tree.tag_configure("ok", foreground=OK)
        self.tree.tag_configure("err", foreground=ERR)
        self.tree.tag_configure("cancel", foreground=MUTED)
        self.config["theme"] = self.theme.get()
        self.applied_theme = self.theme.get()
        if persist:
            save_config(self.config)

    def open_settings(self):
        if self.settings_dialog is not None and self.settings_dialog.window.winfo_exists():
            self.settings_dialog.window.lift()
            self.settings_dialog.window.focus_force()
            return
        self.settings_dialog = SettingsDialog(self)

    def apply_essential_settings(self, theme, folder, parallel, ffmpeg, initial_ffmpeg,
                                 grouping_label=None, network_options=None, notification_options=None):
        """Valide tout, enregistre atomiquement, puis seulement applique à l'interface."""
        folder, ffmpeg = folder.strip(), ffmpeg.strip()
        try:
            if CONFIG_READ_FAILED:
                raise ValueError("Le fichier de réglages n’a pas pu être lu ; corrigez-le avant d’enregistrer.")
            if theme not in THEMES:
                raise ValueError("Choisissez un thème proposé.")
            if not folder:
                raise ValueError("Choisissez un dossier de destination.")
            if folder != self.folder.get() and not os.path.isdir(folder):
                raise ValueError("Le dossier de destination choisi n’existe pas ou est inaccessible.")
            if not re.fullmatch(r"[0-9]+", str(parallel)) or not 1 <= int(parallel) <= 10:
                raise ValueError("Le nombre de téléchargements simultanés doit être compris entre 1 et 10.")
            limit = int(parallel)
            old_limit = self.config.get("simultanes", 2)
            if limit != old_limit and (self.workers or any(j.kind in ("run", "wait") for j in self.jobs.values())):
                raise ValueError("Attendez la fin de toutes les tâches avant de modifier le nombre simultané.")
            if ffmpeg and ffmpeg != initial_ffmpeg:
                expected = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
                if not os.path.isabs(ffmpeg):
                    raise ValueError("Indiquez le chemin complet de l’exécutable FFmpeg.")
                if os.path.basename(ffmpeg).lower() != expected:
                    raise ValueError(f"Sélectionnez un fichier nommé {expected}.")
                valid, detail = check_ffmpeg(ffmpeg)
                if not valid:
                    raise ValueError(detail)
            groups = {label: key for key, label in GROUPING_LABELS.items()}
            if grouping_label is not None and grouping_label not in groups:
                raise ValueError("Choisissez un classement de fichiers proposé.")
            validated_network = validate_network_options(network_options) if network_options is not None else None
            if notification_options is not None and (not isinstance(notification_options, dict)
                    or set(notification_options) != {"completion_sound", "completion_popup"}
                    or any(type(value) is not bool for value in notification_options.values())):
                raise ValueError("Réglages de notification invalides.")
            new_config = dict(self.config)
            new_config.update({"theme": theme, "dossier": folder, "simultanes": limit})
            if grouping_label is not None:
                new_config["folder_grouping"] = groups[grouping_label]
            if validated_network is not None:
                new_config.update(validated_network)
            if notification_options is not None:
                new_config.update(notification_options)
            if ffmpeg:
                new_config["ffmpeg"] = str(Path(ffmpeg).parent)
            else:
                new_config.pop("ffmpeg", None)
            write_settings(CONFIG, new_config)
        except (OSError, ValueError, TypeError, tk.TclError) as error:
            messagebox.showerror("Réglages non enregistrés", str(error))
            return False
        self.config = new_config
        self.folder.set(folder)
        self.parallel.set(limit)
        if ffmpeg != initial_ffmpeg:
            self.ffmpeg = None
        self.theme.set(theme)
        self.change_theme(persist=False)
        return True

    def on_kind(self, first=False):
        self.selections.remember(self.display_kind, self.fmt.get(), self.quality.get())
        self.display_kind = self.kind.get()
        if self.display_kind == "audio":
            self.fmt_box.config(values=list(AUDIO_FORMATS), state="readonly")
            self.fmt.set(self.selections.audio_format)
            self.q_label.config(text="Débit (kbps)")
            self.q_box.config(values=MP3_KBPS)
            self.quality.set(self.selections.bitrate)
            self.thumb_check.state(["!disabled"])
            self.unknown_check.state(["disabled"])
            self.compact_check.state(["disabled"])
        else:
            self.fmt_box.config(values=["MKV", "MP4"], state="readonly")
            self.fmt.set(self.selections.video_format)
            self.q_label.config(text="Résolution max (p)")
            self.q_box.config(values=VIDEO_HEIGHTS)
            self.quality.set(self.selections.height)
            self.thumb_check.state(["disabled"])
            self.unknown_check.state(["!disabled"])
            self.compact_check.state(["!disabled"])
        self.on_format()

    def confirm_compact_video(self):
        if self.compact_video.get() and not messagebox.askyesno(
                "Réduction vidéo",
                "La source téléchargée peut être plus volumineuse que le résultat et nécessiter "
                "beaucoup d’espace temporaire. La conversion prend du temps et ne garantit pas "
                "une taille finale précise. Continuer ?"):
            self.compact_video.set(False)

    def on_format(self):
        if self.kind.get() == "audio" and AUDIO_FORMATS.get(self.fmt.get()) != "mp3":
            self.q_box.config(state="disabled")
        else:
            self.q_box.config(state="readonly")

    # ---------- outils
    def find_tool(self, name):
        exe = name + (".exe" if os.name == "nt" else "")
        for folder in (str(APP_DIR), self.config.get(name, "")):
            if folder and (Path(folder) / exe).exists():
                return str(Path(folder) / exe)
        return shutil.which(name)

    def find_ffmpeg(self):
        if self.ffmpeg:
            return self.ffmpeg
        # Privilégie un FFmpeg choisi par l'utilisateur, sinon le binaire local.
        configured = self.config.get("ffmpeg", "")
        name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        preferred = str(Path(configured) / name) if configured else None
        candidates = [preferred, self.find_tool("ffmpeg"), bundled_ffmpeg()]
        failures = []
        for found in dict.fromkeys(candidate for candidate in candidates if candidate):
            valid, detail = check_ffmpeg(found)
            if valid:
                # Le binaire imageio peut porter un nom différent de ffmpeg.exe.
                self.ffmpeg = found
                return self.ffmpeg
            failures.append(detail)
        if failures:
            messagebox.showwarning("FFmpeg", f"FFmpeg trouvé mais inutilisable : {failures[-1]}\n"
                                   "Choisissez une version fonctionnelle.")
        else:
            messagebox.showinfo("FFmpeg", "Indiquez où se trouve votre exécutable FFmpeg.")
        filename = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
        path = filedialog.askopenfilename(filetypes=[("FFmpeg", filename), ("Tous les fichiers", "*")])
        if not path:
            return None
        if os.path.basename(path).lower() != filename.lower():
            messagebox.showerror("FFmpeg", f"Sélectionnez un fichier nommé {filename}.")
            return None
        valid, detail = check_ffmpeg(path)
        if not valid:
            messagebox.showerror("FFmpeg", detail)
            return None
        self.ffmpeg = path
        self.config["ffmpeg"] = os.path.dirname(path)
        return self.ffmpeg

    def on_links_modified(self, event=None):
        if not self.links.edit_modified():
            return
        self.links.edit_modified(False)
        urls, ignored = normalize_urls(self.links.get("1.0", "end-1c"))
        count = len(urls)
        label = f"{count} lien{'s' if count != 1 else ''} détecté{'s' if count != 1 else ''}" if count else "Aucun lien détecté"
        if ignored:
            label += f" · {len(ignored)} élément(s) non reconnu(s)"
        self.link_count.set(label)

    def paste(self):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if not text:
            return
        self.append_links_text(text)

    def append_links_text(self, text):
        current = self.links.get("1.0", "end-1c")
        separator = "\n" if current and not current[-1].isspace() else ""
        self.links.insert("end", separator + text + ("" if text.endswith("\n") else "\n"))
        self.links.see("end")

    def import_link_file(self):
        path = filedialog.askopenfilename(parent=self.root, title="Importer une liste de liens",
                                          filetypes=[("Fichiers texte", "*.txt"), ("Tous les fichiers", "*")])
        if not path:
            return
        try:
            text = read_link_file(path)
        except (OSError, UnicodeError, ValueError) as error:
            messagebox.showerror("Import impossible", f"Impossible de lire ce fichier texte : {error}")
            return
        if not text.strip():
            messagebox.showinfo("Import", "Le fichier est vide ; aucun lien n’a été ajouté.")
            return
        self.append_links_text(text)

    def choose_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.folder.set(path)

    def write_log(self, text):
        # La rédaction est commune aux messages yt-dlp, erreurs et URLs saisies.
        entry = redact_log(text).strip() + "\n"
        previous = self.log.get("1.0", "end-1c")
        bounded = append_bounded_log(previous, entry)
        self.log.config(state="normal")
        if bounded == previous + entry:
            self.log.insert("end", entry)
        else:
            self.log.delete("1.0", "end")
            self.log.insert("1.0", bounded)
        self.log.see("end")
        self.log.config(state="disabled")

    def clear_log(self):
        if not self.log.get("1.0", "end-1c").strip():
            messagebox.showinfo("Journal vide", "Le journal est déjà vide.")
            return
        if messagebox.askyesno("Effacer le journal", "Effacer le journal affiché ? Les fichiers et les tâches seront conservés."):
            self.log.config(state="normal")
            self.log.delete("1.0", "end")
            self.log.config(state="disabled")

    def copy_log(self):
        text = self.log.get("1.0", "end-1c").rstrip("\n")
        if not text.strip():
            messagebox.showinfo("Journal vide", "Le journal est vide : il n'y a rien à copier.")
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError:
            messagebox.showerror("Presse-papiers", "Impossible de copier le journal. Réessayez.")
            return
        messagebox.showinfo("Journal copié", "Le journal a été copié dans le presse-papiers.")

    def open_folder(self):
        path = self.folder.get()
        if not os.path.isdir(path):
            return
        if os.name == "nt":
            os.startfile(path)
        else:
            subprocess.Popen(["xdg-open", path])

    # ---------- lancement
    def snapshot(self):
        audio = AUDIO_FORMATS.get(self.fmt.get(), "mp3")
        return {
            "kind": self.kind.get(), "audio": audio,
            "video_format": self.fmt.get().lower() if self.kind.get() == "video" else "mkv",
            "kbps": self.quality.get() if self.kind.get() == "audio" else "96",
            "height": self.quality.get() if self.kind.get() == "video" else "480",
            "allow_unknown_height": self.allow_unknown_height.get() if self.kind.get() == "video" else False,
            "compact_video": self.compact_video.get() if self.kind.get() == "video" else False,
            "playlist": self.playlist.get(), "thumb": self.thumb.get(),
            "turbo": self.turbo.get(), "aria2c": self.aria2c,
            "cookies": self.cookies.get(), "folder": self.folder.get(), "ffmpeg": self.ffmpeg,
            **load_network_options(self.config),
        }

    def start(self):
        if self.restart_required:
            messagebox.showinfo("Mise à jour", "Redémarrez l’application avant de lancer un téléchargement.")
            return
        if self.updating:
            messagebox.showinfo("Mise à jour", "Patientez jusqu’à la fin de la mise à jour de yt-dlp.")
            return
        urls, ignored = normalize_urls(self.links.get("1.0", "end"))
        if ignored:
            self.write_log("Ignoré (ce n'est pas un lien) : " + ", ".join(ignored[:5]))
        if not urls:
            messagebox.showwarning("Aucun lien", "Collez au moins un lien (http://… ou https://…).")
            return
        if not self.find_ffmpeg():
            return
        try:
            folder = prepare_destination(self.folder.get())
            output_folder = grouped_destination(folder, load_grouping(self.config), self.kind.get())
            if output_folder != folder:
                output_folder = prepare_destination(output_folder)
        except (OSError, ValueError) as error:
            messagebox.showerror("Dossier inaccessible", f"Impossible d’écrire dans ce dossier : {error}")
            return
        self.folder.set(folder)
        self.save_settings()
        opts = self.snapshot()
        opts["folder"] = output_folder
        for url in urls:
            self.add_job(url, dict(opts))
        self.links.delete("1.0", "end")
        if self.composer.winfo_manager():
            self.toggle_composer()

    def save_settings(self):
        c = self.config
        c.update({"type": self.kind.get(), "dossier": self.folder.get(), "playlist": self.playlist.get(),
                  "miniature": self.thumb.get(), "turbo": self.turbo.get(), "cookies": self.cookies.get(),
                  "theme": self.theme.get(), "allow_unknown_height": self.allow_unknown_height.get(),
                  "compact_video": self.compact_video.get()})
        try:
            c["simultanes"] = max(1, min(10, int(self.parallel.get())))
        except (tk.TclError, ValueError):
            c["simultanes"] = 2
        self.parallel.set(c["simultanes"])
        self.selections.remember(self.display_kind, self.fmt.get(), self.quality.get())
        c.update(self.selections.as_config())
        save_config(c)

    def add_job(self, url, opts):
        if has_active_duplicate(self.jobs.values(), url, opts["folder"]):
            self.write_log("Déjà en attente ou en cours dans ce dossier : " + url)
            return
        job = Job(self.next_id, url, opts)
        self.next_id += 1
        self.jobs[job.id] = job
        self.tree.insert("", "end", iid=str(job.id), values=self.row(job),
                         tags=(job.kind, "odd" if job.id % 2 else "even"))
        if self.queue_filter == 'all' or self.queue_filter == 'active':
            self.tree.see(str(job.id))
        self.refresh_categories()
        self.apply_queue_filter()
        self.all_done_notified = False
        self.refresh_status()
        self.update_queue_controls()
        limit = self.config.get("simultanes", 2)
        with self.lock:
            self.pending.put(job)
            if self.workers < limit:
                self.workers += 1
                threading.Thread(target=self.worker, daemon=True).start()

    def row(self, job):
        from urllib.parse import urlsplit
        try:
            host = (urlsplit(job.url).hostname or "").lower().rstrip(".")
        except ValueError:
            host = ""
        source = ""
        for domains, badge in ((("youtube.com", "youtu.be"), "YT"), (("odysee.com",), "ODY"),
                               (("rumble.com",), "RUM"), (("t.me", "telegram.me"), "TG")):
            if any(host == domain or host.endswith("." + domain) for domain in domains):
                source = f"[{badge}]  "
                break
        return (str(job.id), source + job.title, format_label(job.opts), bar_text(job.pct), job.speed, job.eta, job.state)

    # ---------- travail en arriere-plan
    def worker(self):
        while True:
            with self.lock:
                try:
                    job = self.pending.get_nowait()
                except queue.Empty:
                    self.workers -= 1
                    return
            if job.cancel.is_set():
                self.q.put(("log", f"Tâche {job.id} annulée avant le démarrage."))
                self.post(job, state="Annulé", kind="cancel")
                continue
            self.run_job(job)

    def post(self, job, **fields):
        self.q.put(("job", job.id, fields))

    def run_job(self, job):
        self.post(job, state="Analyse…", kind="run")
        self.q.put(("log", f"Tâche {job.id} · {format_label(job.opts)} : analyse."))
        last = [0.0]
        reported_stages = set()
        task_errors = [""]

        def record_error(message):
            # Le détail reste local à la tâche, limité et masqué avant affichage.
            entry = redact_log(ANSI.sub("", str(message))).strip()
            if entry and entry not in task_errors[0]:
                task_errors[0] = append_bounded_log(task_errors[0], entry + "\n", limit=10000)

        def log_stage(key, description):
            if key not in reported_stages:
                reported_stages.add(key)
                self.q.put(("log", f"Tâche {job.id} : {description}."))

        def hook(d):
            if job.cancel.is_set():
                raise Cancelled()
            info = d.get("info_dict") or {}
            fields = {}
            if info.get("title"):
                idx, total = info.get("playlist_index"), info.get("n_entries")
                prefix = f"[{idx}/{total}] " if idx and total and total > 1 else ""
                fields["title"] = prefix + info["title"]
            if d["status"] == "downloading":
                log_stage("download", "téléchargement")
                now = time.monotonic()
                if now - last[0] < 0.25:
                    return
                last[0] = now
                size = d.get("total_bytes") or d.get("total_bytes_estimate")
                if size:
                    fields["pct"] = (d.get("downloaded_bytes") or 0) * 100 / size
                fields.update(speed=human_speed(d.get("speed")), eta=human_eta(d.get("eta")),
                              state="Téléchargement")
            elif d["status"] == "finished":
                fields.update(pct=None, speed="", eta="", state="Piste téléchargée, traitement…")
            self.post(job, **fields)

        def pp_hook(d):
            if job.cancel.is_set():
                raise Cancelled()
            if d["status"] == "started":
                name = {"ExtractAudio": "Conversion audio…", "TargetBitrateMP3": "Conversion audio…", "Merger": "Fusion vidéo+audio…", "VideoRemuxer": "Préparation vidéo…", "SafeVideoRemuxer": "Préparation vidéo…", "CompactVideo": "Réduction vidéo…",
                        "EmbedThumbnail": "Pochette…", "Metadata": "Métadonnées…"}.get(d["postprocessor"])
                if name:
                    log_stage(d["postprocessor"], name.rstrip("…"))
                    self.post(job, state=name)

        try:
            options = build_ydl_options(job.opts, hook, pp_hook,
                                        JobLogger(lambda m: self.q.put(("log", f"Tâche {job.id} : {m}")), record_error), self.qjs, self.deno)
            if is_rumble_url(job.url):
                self.q.put(("log", f"Tâche {job.id} : compatibilité Rumble Firefox."))
            with create_downloader(options, cancelled=job.cancel.is_set, url=job.url) as ydl:
                code = ydl.download([job.url])
                for existing in ydl.existing_outputs:
                    self.q.put(("log", f"Tâche {job.id} : fichier déjà présent, conservé : {existing}"))
                outputs = list(ydl.final_outputs)
            if code == 0:
                self.q.put(("log", f"Tâche {job.id} terminée : {format_label(job.opts)}."))
                self.post(job, state="Terminé", kind="ok", pct=100, speed="", eta="", output_paths=outputs)
            else:
                self.q.put(("log", f"Tâche {job.id} terminée avec des erreurs : consultez le détail ci-dessus."))
                self.post(job, state="Terminé (erreurs)", kind="err", speed="", eta="", output_paths=outputs,
                          error_detail=task_errors[0].strip() or "La tâche s’est terminée avec des erreurs. Consultez le journal.")
        except DownloadCancelled:
            self.q.put(("log", f"Tâche {job.id} annulée."))
            self.post(job, state="Annulé", kind="cancel", speed="", eta="")
        except Exception as error:
            text = ANSI.sub("", str(error)).strip().splitlines()
            detail = text[-1] if text else str(error)
            hint = error_hint(detail)
            record_error(detail)
            self.q.put(("log", f"Tâche {job.id} · {format_label(job.opts)} : échec.\n{hint}\nDétail : {detail}"))
            self.post(job, state="Échec", kind="err", speed="", eta="",
                      error_detail=redact_log(hint + "\n\n" + task_errors[0].strip()))

    # ---------- actions sur la file
    def selected_jobs(self):
        return [self.jobs[int(i)] for i in self.tree.selection() if int(i) in self.jobs]

    def update_queue_controls(self):
        selected = self.selected_jobs()
        active = ("wait", "run")
        finished = ("ok", "err", "cancel")
        states = (
            (self.cancel_button, any(j.kind in active and not j.cancel.is_set() for j in selected)),
            (self.cancel_all_button, any(j.kind in active and not j.cancel.is_set() for j in self.jobs.values())),
            (self.retry_button, any(j.kind in ("err", "cancel") for j in selected)),
            (self.remove_button, any(j.kind in finished for j in selected)),
            (self.clean_button, any(j.kind in finished for j in self.jobs.values())),
        )
        for button, enabled in states:
            button.state(["!disabled"] if enabled else ["disabled"])

    def cancel_selected(self):
        for job in self.selected_jobs():
            job.cancel.set()
            if job.kind in ("wait", "run"):
                self.post(job, state="Annulation demandée…")

        self.update_queue_controls()

    def cancel_all(self):
        for job in self.jobs.values():
            if job.kind in ("wait", "run"):
                job.cancel.set()
                self.post(job, state="Annulation demandée…")

        self.update_queue_controls()

    def retry_selected(self):
        for job in self.selected_jobs():
            if job.kind in ("err", "cancel"):
                self.add_job(job.url, dict(job.opts))

    def remove_selected(self):
        for job in self.selected_jobs():
            if job.kind in ("ok", "err", "cancel"):
                self.tree.delete(str(job.id))
                del self.jobs[job.id]
        self.refresh_status()
        self.refresh_categories()
        self.apply_queue_filter()

    def clean_done(self):
        for job in list(self.jobs.values()):
            if job.kind in ("ok", "err", "cancel"):
                self.tree.delete(str(job.id))
                del self.jobs[job.id]
        self.refresh_status()
        self.refresh_categories()
        self.apply_queue_filter()

    def copy_link(self):
        jobs = self.selected_jobs()
        if jobs:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(j.url for j in jobs))

    def copy_title(self):
        jobs = self.selected_jobs()
        if not jobs:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(job.title for job in jobs))
        except tk.TclError:
            messagebox.showerror("Presse-papiers", "Impossible de copier le titre.")

    def task_media_path(self, job):
        if job.kind != "ok" or len(job.output_paths) != 1:
            return None
        extension = "mp3" if job.opts.get("kind") == "audio" else job.opts.get("video_format", "mkv")
        return validated_media_output(job.output_paths[0], job.opts.get("folder"), extension)

    def open_local_path(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        except (OSError, ValueError) as error:
            messagebox.showerror("Ouverture impossible", f"Impossible d’ouvrir cet élément : {error}")

    def open_task_file(self):
        jobs = self.selected_jobs()
        if len(jobs) != 1:
            return
        path = self.task_media_path(jobs[0])
        if not path:
            messagebox.showinfo("Fichier indisponible", "Aucun fichier final unique et accessible n’a été identifié pour cette tâche. Ouvrez plutôt son dossier.")
            return
        self.open_local_path(path)

    def open_task_folder(self):
        jobs = self.selected_jobs()
        if len(jobs) != 1:
            return
        job = jobs[0]
        media = self.task_media_path(job)
        folder = str(Path(media).parent) if media else job.opts.get("folder", "")
        if not folder or not os.path.isdir(folder):
            messagebox.showinfo("Dossier indisponible", "Le dossier de cette tâche est introuvable ou inaccessible.")
            return
        self.open_local_path(folder)

    def show_task_error(self):
        jobs = self.selected_jobs()
        if len(jobs) != 1 or jobs[0].kind != "err":
            return None
        job = jobs[0]
        detail = redact_log(job.error_detail or "Aucun détail disponible. Consultez le journal général.")
        window = tk.Toplevel(self.root)
        window.title(f"Erreur de la tâche {job.id}")
        window.transient(self.root)
        window.geometry("660x320")
        window.configure(bg=BG)
        outer = ttk.Frame(window, padding=12)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text=f"Tâche {job.id} — détail de l’erreur", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 8))
        frame = ttk.Frame(outer)
        frame.pack(fill="both", expand=True)
        text = self.make_text(frame, 8)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        scrollbar.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.configure(yscrollcommand=scrollbar.set)
        text.insert("1.0", detail)
        text.config(state="disabled")
        self.bind_edit_menu(text, readonly=True)
        ttk.Label(outer, text="Les secrets courants sont masqués ; vérifiez le contenu avant de le partager.",
                  style="Muted.TLabel", wraplength=620).pack(anchor="w", pady=(8, 4))
        def copy():
            try:
                window.clipboard_clear()
                window.clipboard_append(detail)
            except tk.TclError:
                messagebox.showerror("Presse-papiers", "Impossible de copier l’erreur.", parent=window)
        ttk.Button(outer, text="Copier l’erreur", command=copy).pack(side="right")
        return window

    def context_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            if row not in self.tree.selection():
                self.tree.selection_set(row)
            jobs = self.selected_jobs()
            one = len(jobs) == 1
            self.menu.entryconfigure("Ouvrir le fichier", state="normal" if one and jobs[0].kind == "ok" and len(jobs[0].output_paths) == 1 else "disabled")
            self.menu.entryconfigure("Ouvrir le dossier de la tâche", state="normal" if one else "disabled")
            self.menu.entryconfigure("Voir l’erreur", state="normal" if one and jobs[0].kind == "err" else "disabled")
            try:
                self.menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.menu.grab_release()

    # ---------- mise à jour de la version autonome installée
    def update_log(self, message):
        line = "Mise à jour : " + message
        self.write_log(line)
        try:
            self.app_update_state.mkdir(parents=True, exist_ok=True)
            with (self.app_update_state / "mise-a-jour.log").open("a", encoding="utf-8") as output:
                output.write(line + "\n")
        except OSError:
            pass

    def check_app_update(self):
        if not self.app_update_enabled:
            return
        self.root.after(6 * 60 * 60 * 1000, self.check_app_update)
        if self.app_update_busy or self.app_update_ready:
            return
        self.app_update_busy = True
        self.update_log("vérification en cours")
        def work():
            try:
                self.q.put(("app_update_checked", check_release()))
            except Exception:
                self.q.put(("app_update_error", "vérification impossible ; nouvelle tentative plus tard"))
        threading.Thread(target=work, daemon=True).start()

    def download_app_update(self, info):
        self.update_log("téléchargement en arrière-plan : 0 %")
        def work():
            previous = [-1]
            def progress(percent):
                if percent != previous[0]:
                    previous[0] = percent
                    self.q.put(("app_update_progress", percent))
            try:
                path = download_update(info, self.app_update_state / "telechargements", progress)
                self.q.put(("app_update_ready", info, str(path)))
            except Exception:
                self.q.put(("app_update_error", "téléchargement ou vérification impossible"))
        threading.Thread(target=work, daemon=True).start()

    def install_app_update(self):
        if not self.app_update_ready:
            messagebox.showinfo("Mise à jour", "Une vérification automatique a lieu au démarrage puis périodiquement. Aucune mise à jour n’est prête pour le moment.")
            return
        if any(job.kind in ("run", "wait") for job in self.jobs.values()):
            messagebox.showinfo("Mise à jour", "Attendez la fin des téléchargements avant d’installer la mise à jour.")
            return
        if not messagebox.askyesno("Mise à jour", "Fermer l’application et ouvrir l’assistant d’installation ? Vous devrez confirmer l’installation dans l’assistant."):
            return
        info, installer = self.app_update_ready
        try:
            APP_DIR.resolve().relative_to(CONFIG.parent.resolve())
        except ValueError:
            pass
        else:
            messagebox.showerror("Mise à jour", "L’application se trouve dans le dossier de réglages. Réinstallez-la dans un dossier distinct avant la mise à jour.")
            return
        try:
            CONFIG.parent.resolve().relative_to(APP_DIR.resolve())
        except ValueError:
            pass
        else:
            messagebox.showerror("Mise à jour", "Les réglages se trouvent dans le dossier de l’application. Réinstallez-la dans un dossier distinct avant la mise à jour.")
            return
        try:
            import tempfile
            staging = Path(tempfile.mkdtemp(prefix="assistant-", dir=self.app_update_state))
            helper = staging / "BoitierUpdate.exe"
            shutil.copy2(APP_DIR / "BoitierUpdate.exe", helper)
            self.save_settings()
            self.update_log("installation : fermeture de l’application et ouverture de l’assistant")
            subprocess.Popen([str(helper), "--app", str(APP_DIR), "--installer", installer,
                              "--sha256", info["sha256"], "--pid", str(os.getpid()),
                              "--state", str(self.app_update_state)], close_fds=True)
            self.root.destroy()
        except OSError:
            self.update_log("erreur : impossible de démarrer l’assistant")
            messagebox.showerror("Mise à jour", "Impossible de démarrer l’assistant. L’application n’a pas été modifiée.")

    # ---------- mise a jour de yt-dlp
    def update_ytdlp(self):
        if self.restart_required:
            messagebox.showinfo("Mise à jour", "Redémarrez l’application pour utiliser la version installée.")
            return
        if self.updating:
            return
        if any(j.kind in ("run", "wait") for j in self.jobs.values()):
            messagebox.showinfo("Mise à jour", "Attendez la fin des téléchargements avant de mettre à jour yt-dlp.")
            return
        if getattr(sys, "frozen", False):
            messagebox.showinfo("Mise à jour", "Version autonome : téléchargez la dernière version du logiciel.")
            return
        self.updating = True
        self.upd.config(state="disabled")
        self.status.set("Mise à jour de yt-dlp en cours (internet nécessaire)…")

        def job():
            flags = 0x08000000 if os.name == "nt" else 0
            try:
                res = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default,deno,curl-cffi]"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     text=True, creationflags=flags, timeout=600)
                ok, out = res.returncode == 0, res.stdout[-400:]
            except Exception as error:
                ok, out = False, str(error)
            self.q.put(("updated", ok, out))

        threading.Thread(target=job, daemon=True).start()

    # ---------- boucle d'affichage
    def poll(self):
        changed = False
        categories_changed = False
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "job":
                    job = self.jobs.get(msg[1])
                    if not job:
                        continue
                    if 'kind' in msg[2] and msg[2]['kind'] != job.kind:
                        categories_changed = True
                    for key, value in msg[2].items():
                        setattr(job, key, value)
                    self.tree.item(str(job.id), values=self.row(job),
                                   tags=(job.kind, "odd" if job.id % 2 else "even"))
                    changed = True
                elif msg[0] == "log":
                    self.write_log(msg[1])
                elif msg[0] == "app_update_checked":
                    if msg[1] is None:
                        self.app_update_busy = False
                        self.update_log("aucune nouvelle version ; en attente")
                    else:
                        info = msg[1]
                        self.update_log("version " + info["version"] + " disponible")
                        messagebox.showinfo("Mise à jour", "La version " + info["version"] + " est disponible. Elle va être téléchargée en arrière-plan ; aucune installation ne sera lancée sans votre accord.")
                        self.download_app_update(info)
                elif msg[0] == "app_update_progress":
                    self.update_log("téléchargement : " + str(msg[1]) + " %")
                elif msg[0] == "app_update_ready":
                    self.app_update_busy = False
                    self.app_update_ready = (msg[1], msg[2])
                    self.update_log("prête à être installée")
                    if messagebox.askyesno("Mise à jour prête", "Le téléchargement est terminé. Voulez-vous ouvrir l’assistant d’installation maintenant ?"):
                        self.install_app_update()
                elif msg[0] == "app_update_error":
                    self.app_update_busy = False
                    self.update_log(msg[1])
                elif msg[0] == "updated":
                    self.updating = False
                    self.upd.config(state="normal")
                    if msg[1]:
                        self.restart_required = True
                        messagebox.showinfo("Mise à jour", "yt-dlp est à jour.\nFermez puis rouvrez le logiciel.")
                    else:
                        messagebox.showerror("Mise à jour", "Échec (pas d'internet ?).\n" + msg[2])
        except queue.Empty:
            pass
        if not self.updating and (changed or "…" in self.status.get() or self.status.get() == "Prêt."):
            self.refresh_status()
        if categories_changed:
            self.refresh_categories()
            self.apply_queue_filter()
        elif changed:
            self.apply_queue_filter()
        self.root.after(120, self.poll)

    def refresh_status(self):
        kinds = [j.kind for j in self.jobs.values()]
        if not kinds:
            self.status.set("Prêt.")
            return
        counts = (("run", "en cours"), ("wait", "en attente"), ("ok", "réussi(s)"),
                  ("err", "en erreur"), ("cancel", "annulé(s)"))
        self.status.set(" · ".join(f"{kinds.count(kind)} {label}" for kind, label in counts if kinds.count(kind)))
        if not any(kind in ("run", "wait") for kind in kinds) and not self.all_done_notified:
            self.all_done_notified = True
            notifications = load_notification_options(self.config)
            if notifications["completion_sound"]:
                try:
                    self.root.bell()
                except tk.TclError:
                    pass
            if notifications["completion_popup"]:
                self.show_completion_notice()

    def show_completion_notice(self):
        """Information non modale, sans lien ni titre, fermée automatiquement."""
        window = tk.Toplevel(self.root)
        window.title(f"{APP_NAME} — File terminée")
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="La file est terminée.", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Consultez la liste pour voir les réussites, erreurs ou annulations.",
                  wraplength=400).pack(anchor="w", pady=(8, 12))
        ttk.Button(frame, text="Fermer", command=window.destroy).pack(anchor="e")
        self.root.after(8000, lambda: window.destroy() if window.winfo_exists() else None)

    def on_close(self):
        if self.updating:
            messagebox.showinfo("Mise à jour", "Patientez jusqu’à la fin de la mise à jour avant de quitter.")
            return
        if any(j.kind in ("run", "wait") for j in self.jobs.values()):
            if not messagebox.askyesno("Quitter", "Des téléchargements sont en cours. Quitter quand même ?"):
                return
        self.cancel_all()
        self.save_settings()
        self.root.destroy()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--verification-installation":
        from media_selftest import run_selftest
        raise SystemExit(run_selftest(sys.argv[2], App, APP_DIR))
    window = tk.Tk()
    application = App(window)
    if len(sys.argv) == 3 and sys.argv[1] == "--mise-a-jour-confirmer":
        marker = Path(sys.argv[2])
        if marker.parent == application.app_update_state and re.fullmatch(r"demarrage-[0-9a-f]{32}\.ok", marker.name):
            def confirm_start():
                try:
                    marker.write_text("OK", encoding="ascii")
                    application.update_log("relancé après mise à jour")
                except OSError:
                    application.update_log("erreur : démarrage non confirmé")
            window.after(1500, confirm_start)
    elif len(sys.argv) == 2 and sys.argv[1] == "--mise-a-jour-restauree":
        application.update_log("retour à la version précédente après échec de mise à jour")
        messagebox.showwarning("Mise à jour", "La mise à jour n’a pas abouti. La version précédente a été restaurée.")
    window.mainloop()
