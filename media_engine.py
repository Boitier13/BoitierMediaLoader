"""Options du moteur yt-dlp, sans dépendance à l’interface graphique."""
import os

from media_options import validate_network_options

def build_ydl_options(o, progress_hook, pp_hook, logger, qjs=None, deno=None):
    """Construit les options yt-dlp a partir d'un reglage (dict o)."""
    network = validate_network_options(o)
    runtimes = {"deno": {}, "quickjs": {}, "node": {}}
    if deno:
        runtimes["deno"] = {"path": str(deno)}
    if qjs:
        runtimes["quickjs"] = {"path": str(qjs)}
    if o["kind"] == "audio":
        profile = f"mp3-{int(o['kbps'])}k" if o["audio"] == "mp3" else f"audio-{o['audio']}"
        if o.get("thumb") and o["audio"] != "best":
            profile += "-pochette"
    else:
        profile = f"video-max{int(o['height'])}p" + ("-ou-inconnu" if o.get("allow_unknown_height") else "")
        if o.get("compact_video"):
            profile += "-compact"
    opts = {
        "paths": {"home": o["folder"], "temp": os.path.join(o["folder"], ".boitier-temp")},
        "outtmpl": ("%(playlist_title&{}/|)s%(playlist_index&{} - |)s"
                    "%(title).100s [%(extractor_key)s-%(id)s] [" + profile + "].%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": not o["playlist"],
        "ffmpeg_location": o["ffmpeg"],
        "js_runtimes": runtimes,
        "retries": network["download_retries"],
        "fragment_retries": network["download_retries"],
        "extractor_retries": 3,
        "continuedl": True,
        "socket_timeout": network["timeout_seconds"],
        "concurrent_fragment_downloads": network["fragment_workers"],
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
        video_format = o.get("video_format", "mkv").lower()
        if video_format not in ("mkv", "mp4"):
            raise ValueError("Format vidéo non pris en charge : choisissez MKV ou MP4.")
        h = int(o["height"])
        if o.get("compact_video") and h not in (144, 240, 360, 480, 720):
            raise ValueError("Résolution cible non prise en charge.")
        opts["format"] = (f"bv[height<={h}][vcodec^=avc1]+ba[ext=m4a]/"
                          f"bv[height<={h}]+ba/b[height<={h}]")
        if o.get("allow_unknown_height"):
            # Fallback volontaire : la résolution inconnue peut dépasser le plafond.
            opts["format"] += f"/b[height<=?{h}]"
        if o.get("compact_video"):
            # La source peut dépasser le plafond ; le post-traitement le garantit.
            opts["format"] += "/worstvideo+worstaudio/worst"
        opts["merge_output_format"] = "mkv" if o.get("compact_video") else video_format
    if o["kind"] == "video":
        if o.get("compact_video"):
            pps.append({"key": "CompactVideo", "height": h, "target_format": video_format})
        else:
            # La fusion seule ne convertit pas les flux vidéo déjà multiplexés.
            pps.append({"key": "FFmpegVideoRemuxer", "preferedformat": video_format})
    pps.append({"key": "FFmpegMetadata", "add_metadata": True})
    if o["kind"] == "audio" and o.get("thumb") and o["audio"] != "best":
        opts["writethumbnail"] = True
        pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})
        pps.append({"key": "EmbedThumbnail"})
    opts["postprocessors"] = pps
    return opts
