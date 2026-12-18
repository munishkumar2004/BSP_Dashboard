import logging
import os

from decouple import config

from .model_loader import get_whisper_model

logger = logging.getLogger(__name__)

# Cap audio duration to avoid loading huge files into RAM
AUDIO_MAX_SECONDS = config(
    'AUDIO_MAX_SECONDS', default=300, cast=int
)

try:
    import whisper  # noqa: F401
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False

try:
    import librosa
    import numpy as np  # noqa: F401
    LIBROSA_AVAILABLE = True
except ImportError:
    LIBROSA_AVAILABLE = False


class AudioAnalyzer:
    def __init__(self, audio_path):
        self.audio_path = audio_path

    def get_basic_info(self):
        """Basic audio info."""
        return {
            'file_name': os.path.basename(self.audio_path),
            'size_kb': round(os.path.getsize(self.audio_path) / 1024, 2),
            'format': os.path.splitext(self.audio_path)[1]
            .replace('.', '')
            .upper(),
        }

    def get_audio_features(self):
        """Librosa se audio features."""
        if not LIBROSA_AVAILABLE:
            return {'error': 'librosa not installed'}

        try:
            y, sr = librosa.load(
                self.audio_path, sr=None, duration=AUDIO_MAX_SECONDS
            )
            duration = librosa.get_duration(y=y, sr=sr)

            tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
            if hasattr(tempo, '__len__'):
                tempo = tempo[0]
            tempo = float(tempo)

            return {
                'duration_sec': round(float(duration), 2),
                'sample_rate': int(sr),
                'tempo_bpm': round(tempo, 2),
                'samples': len(y),
            }
        except Exception:
            logger.exception(
                "Audio feature extraction failed for %s", self.audio_path
            )
            return {'error': 'Audio feature extraction failed'}

    def transcribe(self):
        """Whisper se speech-to-text."""
        if not WHISPER_AVAILABLE:
            return {'error': 'Whisper not installed', 'text': ''}

        try:
            model = get_whisper_model()
            result = model.transcribe(
                self.audio_path, language=None, fp16=False
            )
            text = result.get('text', '').strip()
            language = result.get('language', 'unknown')

            return {
                'text': text,
                'language': language,
                'word_count': len(text.split()),
            }
        except Exception:
            logger.exception(
                "Whisper transcription failed for %s", self.audio_path
            )
            return {'error': 'Transcription failed', 'text': ''}

    def get_analysis(self):
        """Sab kuch ek saath."""
        return {
            'basic': self.get_basic_info(),
            'features': self.get_audio_features(),
            'transcription': self.transcribe(),
        }