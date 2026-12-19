"""Adaptation yt-dlp : conversion MP3 au débit demandé, même si la source est déjà MP3."""
import os
from pathlib import Path
import tempfile

import yt_dlp
from yt_dlp.networking.impersonate import ImpersonateTarget
from yt_dlp.postprocessor import get_postprocessor
from yt_dlp.postprocessor.ffmpeg import FFmpegExtractAudioPP
from yt_dlp.utils import DownloadCancelled, PostProcessingError

from media_jobs import LockWaitCancelled, MediaLocks
from media_urls import is_rumble_url

_MEDIA_LOCKS = MediaLocks()


class SafeYoutubeDL(yt_dlp.YoutubeDL):
    def __init__(self, options, cancelled=None, final_audio_ext=None):
        self._boitier_cancelled = cancelled
        self._boitier_audio_ext = final_audio_ext
        self.existing_outputs = []
        super().__init__(options)

    def process_info(self, info_dict):
        home = self.params.get('paths', {}).get('home') or os.curdir
        key = (os.path.normcase(os.path.realpath(home)),
               str(info_dict.get('extractor_key') or info_dict.get('extractor') or ''),
               str(info_dict.get('id') or ''))
        try:
            with _MEDIA_LOCKS.acquire(key, self._boitier_cancelled):
                if self._boitier_audio_ext:
                    final_info = dict(info_dict, ext=self._boitier_audio_ext)
                    final_path = self.prepare_filename(final_info)
                    if final_path and os.path.isfile(final_path):
                        self.existing_outputs.append(final_path)
                        self.report_file_already_downloaded(final_path)
                        return
                return super().process_info(info_dict)
        except LockWaitCancelled as error:
            raise DownloadCancelled() from error


class TargetBitrateMP3PP(FFmpegExtractAudioPP):
    """yt-dlp conserve normalement un MP3 existant au lieu de le réencoder."""

    def run(self, information):
        source = Path(information['filepath'])
        self.check_version()
        if self.get_audio_codec(str(source)) != 'mp3':
            return super().run(information)

        destination = source.with_suffix('.mp3')
        if destination != source and destination.exists():
            raise PostProcessingError(f'Le fichier de destination existe déjà : {destination}')
        fd, temp_name = tempfile.mkstemp(prefix='.boitier-', suffix='.mp3', dir=str(source.parent))
        os.close(fd)
        try:
            self.to_screen(f'Conversion MP3 au débit demandé : {destination}')
            self.run_ffmpeg(str(source), temp_name, 'libmp3lame', self._quality_args('libmp3lame'))
            os.replace(temp_name, destination)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        information['filepath'] = str(destination)
        information['ext'] = 'mp3'
        return ([str(source)] if destination != source else []), information


def create_downloader(options, cancelled=None, url=None):
    """Installe les post-traitements dans leur ordre, via l'API yt-dlp."""
    options = dict(options)
    if url and is_rumble_url(url):
        # Les requêtes de cette tâche Rumble utilisent le profil Firefox de yt-dlp.
        options['impersonate'] = ImpersonateTarget(client='firefox')
    processors = options.pop('postprocessors', [])
    final_audio_ext = next((p.get('preferredcodec') for p in processors
                            if p.get('key') == 'FFmpegExtractAudio'
                            and p.get('preferredcodec') in ('mp3', 'm4a')), None)
    final_ext = final_audio_ext or next((p.get('preferedformat') for p in processors
                                        if p.get('key') == 'FFmpegVideoRemuxer'
                                        and p.get('preferedformat') == 'mkv'), None)
    downloader = SafeYoutubeDL(options, cancelled=cancelled, final_audio_ext=final_ext)
    for entry in processors:
        config = dict(entry)
        key = config.pop('key')
        when = config.pop('when', 'post_process')
        cls = TargetBitrateMP3PP if key == 'FFmpegExtractAudio' and config.get('preferredcodec') == 'mp3' else get_postprocessor(key)
        processor = cls(downloader, **config)
        downloader.add_post_processor(processor, when=when)
        # Les hooks de yt-dlp ont été installés avant l'ajout manuel de ces PP.
        for hook in options.get('postprocessor_hooks', []):
            processor.add_progress_hook(hook)
    return downloader
