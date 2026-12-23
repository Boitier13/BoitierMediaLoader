"""Conserve indépendamment les choix audio et vidéo entre deux changements de mode."""


class SelectionState:
    def __init__(self, settings, audio_formats, bitrates, heights):
        self.audio_formats = audio_formats
        self.bitrates = bitrates
        self.heights = heights
        audio = settings.get('format_audio')
        if audio == 'M4A (sans conversion, rapide)':
            audio = 'M4A (conversion si nécessaire)'
        self.audio_format = audio if audio in audio_formats else next(iter(audio_formats))
        self.bitrate = settings.get('kbps') if settings.get('kbps') in bitrates else '96'
        self.height = settings.get('hauteur') if settings.get('hauteur') in heights else '480'
        self.video_format = settings.get('format_video') if settings.get('format_video') in ('MKV', 'MP4') else 'MKV'

    def remember(self, kind, format_name, quality):
        if kind == 'audio':
            if format_name in self.audio_formats:
                self.audio_format = format_name
            if quality in self.bitrates:
                self.bitrate = quality
        elif kind == 'video':
            if format_name in ('MKV', 'MP4'):
                self.video_format = format_name
            if quality in self.heights:
                self.height = quality

    def as_config(self):
        return {'format_audio': self.audio_format, 'format_video': self.video_format,
                'kbps': self.bitrate, 'hauteur': self.height}
