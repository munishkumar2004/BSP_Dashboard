import logging
import threading

from decouple import config

logger = logging.getLogger(__name__)

_yolo_lock = threading.Lock()
_whisper_lock = threading.Lock()

_yolo_model = None
_whisper_models = {}


def get_yolo_model():
    """Lazy, thread-safe singleton YOLO loader."""
    global _yolo_model
    if _yolo_model is None:
        with _yolo_lock:
            if _yolo_model is None:
                from ultralytics import YOLO  # lazy import

                weights = config('YOLO_MODEL_PATH', default='yolov8n.pt')
                logger.info("Loading YOLO model: %s", weights)
                _yolo_model = YOLO(weights)
    return _yolo_model


def get_whisper_model(model_name=None):
    """Lazy, thread-safe Whisper loader (cached per model name)."""
    name = model_name or config('WHISPER_MODEL', default='base')
    if name not in _whisper_models:
        with _whisper_lock:
            if name not in _whisper_models:
                import whisper  # lazy import

                logger.info("Loading Whisper model: %s", name)
                _whisper_models[name] = whisper.load_model(name)
    return _whisper_models[name]