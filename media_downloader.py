"""Adaptation yt-dlp : conversion MP3 au débit demandé, même si la source est déjà MP3."""
import os
from pathlib import Path
import tempfile

import yt_dlp
from yt_dlp.networking.impersonate import ImpersonateTarget
from yt_dlp.postprocessor import get_postprocessor
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.postprocessor.ffmpeg import (FFmpegExtractAudioPP, FFmpegPostProcessor,
                                        FFmpegVideoRemuxerPP, resolve_mapping)
from yt_dlp.utils import DownloadCancelled, PostProcessingError, replace_extension

from media_destination import validated_media_output
from media_jobs import LockWaitCancelled, MediaLocks
from media_urls import is_rumble_url

_MEDIA_LOCKS = MediaLocks()


class SafeYoutubeDL(yt_dlp.YoutubeDL):
    def __init__(self, options, cancelled=None, final_audio_ext=None):
        self._boitier_cancelled = cancelled
        self._boitier_audio_ext = final_audio_ext
        self.existing_outputs = []
        self.final_outputs = []
        self._final_output_seen = set()
        super().__init__(options)
        # yt-dlp appelle ce hook après post-traitement et déplacement final.
        self.add_post_hook(self._record_output)

    def _record_output(self, path):
        home = self.params.get('paths', {}).get('home') or os.curdir
        result = validated_media_output(path, home, self._boitier_audio_ext)
        if result and result not in self._final_output_seen:
            self._final_output_seen.add(result)
            self.final_outputs.append(result)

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
                        self._record_output(final_path)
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


class SafeVideoRemuxerPP(FFmpegVideoRemuxerPP):
    """Ne publie le conteneur final qu'après un remultiplexage réussi."""

    @PostProcessor._restrict_to(images=False)
    def run(self, info):
        source = info['filepath']
        source_ext = info['ext'].lower()
        target, skip = resolve_mapping(source_ext, self.mapping)
        if skip:
            self.to_screen(f'Pas de remultiplexage : {skip}')
            return [], info
        destination = replace_extension(source, target, source_ext)
        if os.path.exists(destination):
            raise PostProcessingError(f'Le fichier de destination existe déjà : {destination}')
        fd, temporary = tempfile.mkstemp(prefix='.boitier-', suffix='.' + target,
                                         dir=os.path.dirname(os.path.abspath(destination)))
        os.close(fd)
        try:
            self.to_screen(f'Préparation {target.upper()} : {destination}')
            self.run_ffmpeg(source, temporary, self._options(target))
            cancelled = getattr(self._downloader, '_boitier_cancelled', None)
            if cancelled and cancelled():
                raise DownloadCancelled()
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        info['filepath'] = destination
        info['format'] = info['ext'] = target
        return [source], info


class CompactVideoPP(FFmpegPostProcessor):
    """Réencode en basse résolution sans remplacer la source avant succès."""

    def __init__(self, downloader=None, height=None, target_format=None):
        super().__init__(downloader)
        if height not in (144, 240, 360, 480, 720) or target_format not in ('mp4', 'mkv'):
            raise ValueError('Profil vidéo compact invalide')
        self.height = height
        self.target_format = target_format

    @PostProcessor._restrict_to(audio=False, images=False)
    def run(self, info):
        source = info['filepath']
        destination = replace_extension(source, self.target_format, info['ext'].lower())
        if destination != source and os.path.exists(destination):
            raise PostProcessingError(f'Le fichier de destination existe déjà : {destination}')
        fd, temporary = tempfile.mkstemp(prefix='.boitier-compact-', suffix='.' + self.target_format,
                                         dir=os.path.dirname(os.path.abspath(destination)))
        os.close(fd)
        scale = (f"scale=w='max(2,trunc(iw*min(1,{self.height}/ih)/2)*2)':"
                 f"h='max(2,trunc(ih*min(1,{self.height}/ih)/2)*2)'")
        try:
            self.to_screen(f'Conversion vidéo en {self.height}p maximum (H.264/AAC).')
            self.run_ffmpeg(source, temporary, ['-map', '0:v:0', '-map', '0:a?',
                '-vf', scale, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '30',
                '-c:a', 'aac', '-b:a', '64k'])
            cancelled = getattr(self._downloader, '_boitier_cancelled', None)
            if cancelled and cancelled():
                raise DownloadCancelled()
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        info['filepath'] = destination
        info['format'] = info['ext'] = self.target_format
        return ([source] if destination != source else []), info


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
                                        and p.get('preferedformat') in ('mkv', 'mp4')), None)
    final_ext = final_ext or next((p.get('target_format') for p in processors
                                   if p.get('key') == 'CompactVideo'
                                   and p.get('target_format') in ('mkv', 'mp4')), None)
    downloader = SafeYoutubeDL(options, cancelled=cancelled, final_audio_ext=final_ext)
    for entry in processors:
        config = dict(entry)
        key = config.pop('key')
        when = config.pop('when', 'post_process')
        if key == 'FFmpegExtractAudio' and config.get('preferredcodec') == 'mp3':
            cls = TargetBitrateMP3PP
        elif key == 'FFmpegVideoRemuxer':
            cls = SafeVideoRemuxerPP
        elif key == 'CompactVideo':
            cls = CompactVideoPP
        else:
            cls = get_postprocessor(key)
        processor = cls(downloader, **config)
        downloader.add_post_processor(processor, when=when)
        # Les hooks de yt-dlp ont été installés avant l'ajout manuel de ces PP.
        for hook in options.get('postprocessor_hooks', []):
            processor.add_progress_hook(hook)
    return downloader
