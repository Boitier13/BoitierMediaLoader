# -*- coding: utf-8 -*-
"""
MediaLoader - telechargeur audio / video (yt-dlp + ffmpeg).
YouTube, Odysee, Rumble, Telegram (posts publics), liens directs et ~1800 autres sites.
"""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled
except ImportError:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror("Installation manquante",
                         "yt-dlp n'est pas installé.\nDouble-cliquez d'abord sur INSTALLER.bat.")
    raise SystemExit

APP_NAME = "MediaLoader"
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG = APP_DIR / "reglages.json"

# ----------------------------------------------------------------- reglages
AUDIO_FORMATS = {
    "MP3 (compatible partout)": "mp3",
    "M4A (sans conversion, rapide)": "m4a",
    "Original (le plus rapide)": "best",
}
MP3_KBPS = ["32", "48", "64", "96", "128", "160", "192", "256", "320"]
VIDEO_HEIGHTS = ["144", "240", "360", "480", "720"]
BROWSERS = ["Aucun", "Firefox", "Edge", "Chrome", "Brave"]
URL_SPLIT = re.compile(r"\s+")
ANSI = re.compile(r"\x1b\[[0-9;]*m")

BG, PANEL, PANEL2, BORDER = "#16191f", "#1f232b", "#2a2f39", "#343a47"
FG, MUTED = "#e8eaed", "#98a1b0"
ACCENT, OK, ERR = "#4f8cff", "#4cd08a", "#ff6b6b"
FONT = ("Segoe UI", 10)


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(data):
    try:
        CONFIG.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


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
    full = int(pct / 10)
    return "█" * full + "░" * (10 - full) + f" {pct:3.0f} %"


def normalize_urls(text):
    urls, ignored = [], []
    for token in URL_SPLIT.split(text.strip()):
        if not token:
            continue
        if token.lower().startswith(("http://", "https://")):
            urls.append(token)
        elif "." in token and "/" in token:
            urls.append("https://" + token)
        else:
            ignored.append(token)
    return urls, ignored


def format_label(o):
    if o["kind"] == "audio":
        return {"mp3": f"MP3 {o['kbps']} kbps", "m4a": "M4A", "best": "Audio original"}[o["audio"]]
    return f"MP4 ≤{o['height']}p"


# ------------------------------------------------------------ moteur yt-dlp
class Cancelled(DownloadCancelled):
    pass


class JobLogger:
    def __init__(self, post_log):
        self.post_log = post_log

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        self.post_log("Avertissement : " + ANSI.sub("", msg))

    def error(self, msg):
        self.post_log(ANSI.sub("", msg))


def build_ydl_options(o, progress_hook, pp_hook, logger, qjs=None):
    """Construit les options yt-dlp a partir d'un reglage (dict o)."""
    runtimes = {"deno": {}, "quickjs": {}, "node": {}}
    if qjs:
        runtimes["quickjs"] = {"path": str(qjs)}
    opts = {
        "paths": {"home": o["folder"]},
        "outtmpl": "%(playlist_title&{}/|)s%(playlist_index&{} - |)s%(title).100s.%(ext)s",
        "windowsfilenames": True,
        "noplaylist": not o["playlist"],
        "ffmpeg_location": o["ffmpeg"],
        "js_runtimes": runtimes,
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "continuedl": True,
        "socket_timeout": 30,
        "concurrent_fragment_downloads": 8,   # DASH/HLS : plusieurs morceaux en parallele
        "http_chunk_size": 10 * 1024 * 1024,  # evite le bridage de YouTube
        "updatetime": False,
        "noprogress": True,
        "quiet": True,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [pp_hook],
        "logger": logger,
    }
    if o["playlist"]:
        opts["ignoreerrors"] = "only_download"
    if o.get("cookies") and o["cookies"] != "Aucun":
        opts["cookiesfrombrowser"] = (o["cookies"].lower(),)
    if o.get("turbo") and o.get("aria2c"):
        opts["external_downloader"] = {"http": str(o["aria2c"])}

    pps = []
    if o["kind"] == "audio":
        if o["audio"] == "m4a":
            opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"
        else:
            opts["format"] = "bestaudio/best"
        if o["audio"] in ("mp3", "m4a"):
            pp = {"key": "FFmpegExtractAudio", "preferredcodec": o["audio"]}
            if o["audio"] == "mp3":
                pp["preferredquality"] = str(o["kbps"])
            pps.append(pp)
    else:
        h = int(o["height"])
        opts["format"] = (f"bv*[height<={h}][vcodec^=avc1]+ba[ext=m4a]/"
                          f"bv*[height<={h}]+ba/b[height<={h}]/b")
        opts["merge_output_format"] = "mp4"
    pps.append({"key": "FFmpegMetadata", "add_metadata": True})
    if o["kind"] == "audio" and o.get("thumb") and o["audio"] != "best":
        opts["writethumbnail"] = True
        pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
        pps.append({"key": "EmbedThumbnail"})
    opts["postprocessors"] = pps
    return opts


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
        self.cancel = threading.Event()


# ------------------------------------------------------------------ interface
class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.config = load_config()
        self.jobs = {}
        self.next_id = 1
        self.pending = queue.Queue()
        self.lock = threading.Lock()
        self.workers = 0
        self.ffmpeg = None
        self.aria2c = self.find_tool("aria2c")
        self.qjs = APP_DIR / "qjs.exe" if (APP_DIR / "qjs.exe").exists() else None
        self.all_done_notified = True

        root.title(f"{APP_NAME}  -  yt-dlp {yt_dlp.version.__version__}")
        root.geometry("1000x720")
        root.minsize(860, 620)
        self.setup_style()
        self.build_ui()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(120, self.poll)

    # ---------- style
    def setup_style(self):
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
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("Card.TLabel", background=PANEL, foreground=FG)
        st.configure("Muted.TLabel", background=BG, foreground=MUTED)
        st.configure("Title.TLabel", background=BG, font=("Segoe UI Semibold", 20))
        st.configure("TButton", padding=(12, 6), background=PANEL2, foreground=FG, borderwidth=0, focuscolor=PANEL2)
        st.map("TButton", background=[("active", "#38404e"), ("disabled", PANEL)],
               foreground=[("disabled", MUTED)])
        st.configure("Accent.TButton", background=ACCENT, foreground="white",
                     font=("Segoe UI Semibold", 11), padding=(18, 10))
        st.map("Accent.TButton", background=[("active", "#6aa0ff"), ("disabled", "#2f3b52")])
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
                     rowheight=30, borderwidth=0)
        st.map("Treeview", background=[("selected", "#2d3b57")], foreground=[("selected", "white")])
        st.configure("Treeview.Heading", background=PANEL2, foreground=MUTED, relief="flat",
                     font=("Segoe UI Semibold", 9), padding=6)
        st.map("Treeview.Heading", background=[("active", PANEL2)])
        st.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=PANEL, arrowcolor=FG, borderwidth=0)

    def make_text(self, parent, height):
        return tk.Text(parent, height=height, bg=PANEL2, fg=FG, insertbackground=FG, relief="flat",
                       font=FONT, highlightthickness=1, highlightbackground=BORDER,
                       highlightcolor=ACCENT, padx=8, pady=6, wrap="word")

    # ---------- construction
    def build_ui(self):
        c = self.config
        outer = ttk.Frame(self.root, padding=(18, 14))
        outer.pack(fill="both", expand=True)

        head = ttk.Frame(outer)
        head.pack(fill="x")
        ttk.Label(head, text=APP_NAME, style="Title.TLabel").pack(side="left")
        ttk.Label(head, text="   YouTube · Odysee · Rumble · Telegram · liens directs · 1800+ sites",
                  style="Muted.TLabel").pack(side="left", pady=(8, 0))

        # carte liens
        card = ttk.Frame(outer, style="Card.TFrame", padding=12)
        card.pack(fill="x", pady=(10, 8))
        top = ttk.Frame(card, style="Card.TFrame")
        top.pack(fill="x")
        ttk.Label(top, text="Liens (un par ligne)", style="Card.TLabel").pack(side="left")
        ttk.Button(top, text="Effacer", command=lambda: self.links.delete("1.0", "end")).pack(side="right")
        ttk.Button(top, text="Coller", command=self.paste).pack(side="right", padx=6)
        self.links = self.make_text(card, 4)
        self.links.pack(fill="x", pady=(6, 0))

        # carte options
        opt = ttk.Frame(outer, style="Card.TFrame", padding=12)
        opt.pack(fill="x", pady=(0, 8))
        self.kind = tk.StringVar(value=c.get("type", "audio"))
        self.fmt = tk.StringVar()
        self.quality = tk.StringVar()
        self.playlist = tk.BooleanVar(value=c.get("playlist", False))
        self.thumb = tk.BooleanVar(value=c.get("miniature", False))
        self.turbo = tk.BooleanVar(value=c.get("turbo", False) and bool(self.aria2c))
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
        r2.pack(fill="x", pady=(10, 0))
        ttk.Label(r2, text="Enregistrer dans", style="Card.TLabel").pack(side="left")
        ttk.Entry(r2, textvariable=self.folder).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(r2, text="Choisir…", command=self.choose_folder).pack(side="left")

        r3 = ttk.Frame(opt, style="Card.TFrame")
        r3.pack(fill="x", pady=(10, 0))
        ttk.Checkbutton(r3, text="Playlist complète", variable=self.playlist).pack(side="left")
        self.thumb_check = ttk.Checkbutton(r3, text="Pochette dans le MP3/M4A", variable=self.thumb)
        self.thumb_check.pack(side="left", padx=14)
        turbo = ttk.Checkbutton(r3, text="Mode turbo (aria2c)", variable=self.turbo)
        turbo.pack(side="left")
        if not self.aria2c:
            turbo.state(["disabled"])
        ttk.Label(r3, text="Simultanés", style="Card.TLabel").pack(side="right")
        ttk.Spinbox(r3, from_=1, to=4, width=3, textvariable=self.parallel).pack(side="right", padx=(0, 6))
        ttk.Combobox(r3, textvariable=self.cookies, values=BROWSERS, state="readonly",
                     width=9).pack(side="right", padx=(0, 18))
        ttk.Label(r3, text="Cookies du navigateur", style="Card.TLabel").pack(side="right", padx=(0, 6))

        self.go = ttk.Button(outer, text="TÉLÉCHARGER", style="Accent.TButton", command=self.start)
        self.go.pack(fill="x", pady=(0, 8))

        # file d'attente
        box = ttk.Frame(outer)
        box.pack(fill="both", expand=True)
        cols = ("titre", "format", "progress", "speed", "eta", "state")
        self.tree = ttk.Treeview(box, columns=cols, show="headings", selectmode="extended")
        for col, text, width, anchor in (("titre", "Titre / lien", 340, "w"), ("format", "Format", 110, "w"),
                                         ("progress", "Progression", 150, "w"), ("speed", "Vitesse", 90, "e"),
                                         ("eta", "Reste", 60, "e"), ("state", "État", 130, "w")):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "titre"))
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.tag_configure("ok", foreground=OK)
        self.tree.tag_configure("err", foreground=ERR)
        self.tree.tag_configure("cancel", foreground=MUTED)
        self.tree.bind("<Button-3>", self.context_menu)
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.menu = tk.Menu(self.root, tearoff=0, bg=PANEL2, fg=FG, activebackground=ACCENT, bd=0)
        for label, cmd in (("Annuler", self.cancel_selected), ("Réessayer", self.retry_selected),
                           ("Copier le lien", self.copy_link), ("Retirer de la liste", self.remove_selected)):
            self.menu.add_command(label=label, command=cmd)

        # barre du bas
        bottom = ttk.Frame(outer)
        bottom.pack(fill="x", pady=(8, 4))
        ttk.Button(bottom, text="Annuler la sélection", command=self.cancel_selected).pack(side="left")
        ttk.Button(bottom, text="Tout annuler", command=self.cancel_all).pack(side="left", padx=6)
        ttk.Button(bottom, text="Nettoyer les terminés", command=self.clean_done).pack(side="left")
        ttk.Button(bottom, text="Ouvrir le dossier", command=self.open_folder).pack(side="left", padx=6)
        self.upd = ttk.Button(bottom, text="Mettre à jour yt-dlp", command=self.update_ytdlp)
        self.upd.pack(side="right")
        self.status = tk.StringVar(value="Prêt.")
        ttk.Label(outer, textvariable=self.status, style="Muted.TLabel").pack(anchor="w")

        self.log = self.make_text(outer, 4)
        self.log.pack(fill="x", pady=(6, 0))
        self.log.config(state="disabled")

        self.on_kind(first=True)

    # ---------- options dependantes
    def on_kind(self, first=False):
        c = self.config
        if self.kind.get() == "audio":
            self.fmt_box.config(values=list(AUDIO_FORMATS), state="readonly")
            saved = c.get("format_audio")
            self.fmt.set(saved if saved in AUDIO_FORMATS else list(AUDIO_FORMATS)[0])
            self.q_label.config(text="Débit (kbps)")
            self.q_box.config(values=MP3_KBPS)
            self.quality.set(c.get("kbps", "96") if c.get("kbps", "96") in MP3_KBPS else "96")
            self.thumb_check.state(["!disabled"])
        else:
            self.fmt_box.config(values=["MP4 (compatible)"], state="disabled")
            self.fmt.set("MP4 (compatible)")
            self.q_label.config(text="Résolution (p)")
            self.q_box.config(values=VIDEO_HEIGHTS)
            self.quality.set(c.get("hauteur", "480") if c.get("hauteur", "480") in VIDEO_HEIGHTS else "480")
            self.thumb_check.state(["disabled"])
        self.on_format()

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
        found = self.find_tool("ffmpeg")
        if found:
            self.ffmpeg = os.path.dirname(found)
            return self.ffmpeg
        messagebox.showinfo("ffmpeg", "Montrez-moi où se trouve votre fichier ffmpeg.exe.")
        path = filedialog.askopenfilename(filetypes=[("ffmpeg", "ffmpeg.exe")])
        if path:
            self.ffmpeg = os.path.dirname(path)
            self.config["ffmpeg"] = self.ffmpeg
            return self.ffmpeg
        return None

    def paste(self):
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        self.links.insert("end", text + "\n")

    def choose_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.folder.set(path)

    def write_log(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text.strip() + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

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
            "kbps": self.quality.get() if self.kind.get() == "audio" else "96",
            "height": self.quality.get() if self.kind.get() == "video" else "480",
            "playlist": self.playlist.get(), "thumb": self.thumb.get(),
            "turbo": self.turbo.get(), "aria2c": self.aria2c,
            "cookies": self.cookies.get(), "folder": self.folder.get(), "ffmpeg": self.ffmpeg,
        }

    def start(self):
        urls, ignored = normalize_urls(self.links.get("1.0", "end"))
        if ignored:
            self.write_log("Ignoré (ce n'est pas un lien) : " + ", ".join(ignored[:5]))
        if not urls:
            messagebox.showwarning("Aucun lien", "Collez au moins un lien (http://… ou https://…).")
            return
        if not self.find_ffmpeg():
            return
        folder = self.folder.get()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            messagebox.showerror("Dossier introuvable", "Choisissez un dossier existant (clé branchée ?).")
            return
        self.save_settings()
        opts = self.snapshot()
        for url in urls:
            self.add_job(url, dict(opts))
        self.links.delete("1.0", "end")

    def save_settings(self):
        c = self.config
        c.update({"type": self.kind.get(), "dossier": self.folder.get(), "playlist": self.playlist.get(),
                  "miniature": self.thumb.get(), "turbo": self.turbo.get(), "cookies": self.cookies.get()})
        try:
            c["simultanes"] = max(1, min(4, int(self.parallel.get())))
        except (tk.TclError, ValueError):
            c["simultanes"] = 2
        if self.kind.get() == "audio":
            c["format_audio"] = self.fmt.get()
            c["kbps"] = self.quality.get()
        else:
            c["hauteur"] = self.quality.get()
        save_config(c)

    def add_job(self, url, opts):
        job = Job(self.next_id, url, opts)
        self.next_id += 1
        self.jobs[job.id] = job
        self.tree.insert("", "end", iid=str(job.id), values=self.row(job))
        self.tree.see(str(job.id))
        self.all_done_notified = False
        limit = self.config.get("simultanes", 2)
        with self.lock:
            self.pending.put(job)
            if self.workers < limit:
                self.workers += 1
                threading.Thread(target=self.worker, daemon=True).start()

    def row(self, job):
        return (job.title, format_label(job.opts), bar_text(job.pct), job.speed, job.eta, job.state)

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
                self.post(job, state="Annulé", kind="cancel")
                continue
            self.run_job(job)

    def post(self, job, **fields):
        self.q.put(("job", job.id, fields))

    def run_job(self, job):
        self.post(job, state="Analyse…", kind="run")
        last = [0.0]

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
                fields.update(pct=100, speed="", eta="", state="Traitement…")
            self.post(job, **fields)

        def pp_hook(d):
            if d["status"] == "started":
                name = {"ExtractAudio": "Conversion audio…", "Merger": "Fusion vidéo+audio…",
                        "EmbedThumbnail": "Pochette…", "Metadata": "Métadonnées…"}.get(d["postprocessor"])
                if name:
                    self.post(job, state=name)

        options = build_ydl_options(job.opts, hook, pp_hook,
                                    JobLogger(lambda m: self.q.put(("log", m))), self.qjs)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                code = ydl.download([job.url])
            if code == 0:
                self.post(job, state="Terminé", kind="ok", pct=100, speed="", eta="")
            else:
                self.post(job, state="Terminé (erreurs)", kind="err", speed="", eta="")
        except DownloadCancelled:
            self.post(job, state="Annulé", kind="cancel", speed="", eta="")
        except Exception as error:
            text = ANSI.sub("", str(error)).strip().splitlines()
            self.q.put(("log", f"Échec : {job.url}\n{text[-1] if text else error}"))
            self.post(job, state="Échec", kind="err", speed="", eta="")

    # ---------- actions sur la file
    def selected_jobs(self):
        return [self.jobs[int(i)] for i in self.tree.selection() if int(i) in self.jobs]

    def cancel_selected(self):
        for job in self.selected_jobs():
            job.cancel.set()
            if job.kind == "wait":
                self.post(job, state="Annulé", kind="cancel")

    def cancel_all(self):
        for job in self.jobs.values():
            if job.kind in ("wait", "run"):
                job.cancel.set()

    def retry_selected(self):
        for job in self.selected_jobs():
            if job.kind in ("err", "cancel"):
                self.add_job(job.url, dict(job.opts))

    def remove_selected(self):
        for job in self.selected_jobs():
            if job.kind in ("ok", "err", "cancel"):
                self.tree.delete(str(job.id))
                del self.jobs[job.id]

    def clean_done(self):
        for job in list(self.jobs.values()):
            if job.kind in ("ok", "cancel"):
                self.tree.delete(str(job.id))
                del self.jobs[job.id]

    def copy_link(self):
        jobs = self.selected_jobs()
        if jobs:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(j.url for j in jobs))

    def context_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            if row not in self.tree.selection():
                self.tree.selection_set(row)
            self.menu.tk_popup(event.x_root, event.y_root)

    # ---------- mise a jour de yt-dlp
    def update_ytdlp(self):
        if getattr(sys, "frozen", False):
            messagebox.showinfo("Mise à jour", "Version autonome : téléchargez la dernière version du logiciel.")
            return
        self.upd.config(state="disabled")
        self.status.set("Mise à jour de yt-dlp en cours (internet nécessaire)…")

        def job():
            flags = 0x08000000 if os.name == "nt" else 0
            try:
                res = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp[default,deno]"],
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
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "job":
                    job = self.jobs.get(msg[1])
                    if not job:
                        continue
                    for key, value in msg[2].items():
                        setattr(job, key, value)
                    self.tree.item(str(job.id), values=self.row(job),
                                   tags=(job.kind,) if job.kind in ("ok", "err", "cancel") else ())
                    changed = True
                elif msg[0] == "log":
                    self.write_log(msg[1])
                elif msg[0] == "updated":
                    self.upd.config(state="normal")
                    if msg[1]:
                        messagebox.showinfo("Mise à jour", "yt-dlp est à jour.\nFermez puis rouvrez le logiciel.")
                    else:
                        messagebox.showerror("Mise à jour", "Échec (pas d'internet ?).\n" + msg[2])
        except queue.Empty:
            pass
        if changed or "…" in self.status.get() or self.status.get() == "Prêt.":
            self.refresh_status()
        self.root.after(120, self.poll)

    def refresh_status(self):
        kinds = [j.kind for j in self.jobs.values()]
        run, wait = kinds.count("run"), kinds.count("wait")
        done, err = kinds.count("ok"), kinds.count("err")
        if run + wait:
            self.status.set(f"{run} en cours · {wait} en attente · {done} terminés" + (f" · {err} en erreur" if err else ""))
        elif kinds:
            self.status.set(f"Terminé : {done} réussi(s)" + (f", {err} en erreur" if err else "") + ".")
            if not self.all_done_notified:
                self.all_done_notified = True
                self.root.bell()
        else:
            self.status.set("Prêt.")

    def on_close(self):
        if any(j.kind in ("run", "wait") for j in self.jobs.values()):
            if not messagebox.askyesno("Quitter", "Des téléchargements sont en cours. Quitter quand même ?"):
                return
        self.cancel_all()
        self.save_settings()
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
