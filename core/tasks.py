import logging
import os

from celery import shared_task
from django.core.cache import cache
from django.db import close_old_connections

logger = logging.getLogger(__name__)

MEDIA_STATUS_TIMEOUT = 3600


def _fail_status(media_type, item_id, message='Analysis failed'):
    cache.set(
        f'{media_type}_status_{item_id}',
        f'failed: {message}',
        timeout=MEDIA_STATUS_TIMEOUT,
    )


@shared_task(bind=True)
def analyze_video_task(self, video_id):
    """Video analysis background mein chalao."""
    from .models import VideoDataset
    from analytics.video_analyzer import VideoAnalyzer

    close_old_connections()
    try:
        try:
            video = VideoDataset.objects.get(id=video_id)
        except VideoDataset.DoesNotExist:
            _fail_status('video', video_id, 'Video not found')
            return {'status': 'failed', 'error': 'Video not found'}

        cache.set(
            f'video_status_{video_id}',
            'processing',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        analyzer = VideoAnalyzer(video.video.path)
        analysis = analyzer.get_analysis()

        cache.set(
            f'video_result_{video_id}',
            analysis,
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        cache.set(
            f'video_status_{video_id}',
            'completed',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        return {'status': 'success', 'video_id': video_id}

    except Exception:
        logger.exception("Video analysis task failed for id=%s", video_id)
        _fail_status('video', video_id)
        return {'status': 'failed', 'error': 'Analysis failed'}
    finally:
        close_old_connections()


@shared_task(bind=True)
def analyze_audio_task(self, audio_id):
    """Audio analysis background mein chalao."""
    from .models import AudioDataset
    from analytics.audio_analyzer import AudioAnalyzer

    close_old_connections()
    try:
        try:
            audio = AudioDataset.objects.get(id=audio_id)
        except AudioDataset.DoesNotExist:
            _fail_status('audio', audio_id, 'Audio not found')
            return {'status': 'failed', 'error': 'Audio not found'}

        cache.set(
            f'audio_status_{audio_id}',
            'processing',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        analyzer = AudioAnalyzer(audio.audio.path)
        analysis = analyzer.get_analysis()

        cache.set(
            f'audio_result_{audio_id}',
            analysis,
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        cache.set(
            f'audio_status_{audio_id}',
            'completed',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        return {'status': 'success', 'audio_id': audio_id}

    except Exception:
        logger.exception("Audio analysis task failed for id=%s", audio_id)
        _fail_status('audio', audio_id)
        return {'status': 'failed', 'error': 'Analysis failed'}
    finally:
        close_old_connections()


@shared_task(bind=True)
def analyze_image_task(self, image_id):
    """Image analysis background mein chalao."""
    from .models import ImageDataset
    from analytics.image_analyzer import ImageAnalyzer

    close_old_connections()
    try:
        try:
            image = ImageDataset.objects.get(id=image_id)
        except ImageDataset.DoesNotExist:
            _fail_status('image', image_id, 'Image not found')
            return {'status': 'failed', 'error': 'Image not found'}

        cache.set(
            f'image_status_{image_id}',
            'processing',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        analyzer = ImageAnalyzer(image.image.path)
        analysis = analyzer.get_analysis()

        cache.set(
            f'image_result_{image_id}',
            analysis,
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        cache.set(
            f'image_status_{image_id}',
            'completed',
            timeout=MEDIA_STATUS_TIMEOUT,
        )
        return {'status': 'success', 'image_id': image_id}

    except Exception:
        logger.exception("Image analysis task failed for id=%s", image_id)
        _fail_status('image', image_id)
        return {'status': 'failed', 'error': 'Analysis failed'}
    finally:
        close_old_connections()