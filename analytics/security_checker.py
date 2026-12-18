import logging
import os
import threading

from decouple import config
from detectzoo import load_detector
from nsfw_image_detector import NSFWDetector
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)

# Configurable behavior
AI_CONFIDENCE_THRESHOLD = config(
    'AI_CONFIDENCE_THRESHOLD', default=0.50, cast=float
)
# Agar True ho to optional deepfake model load fail hone par bhi reject karega.
# Default False rakha hai taaki agar koi optional model environment me missing ho
# to app crash/block na ho (compat mode), par corrupt/NSFW images still reject hongi.
FAIL_CLOSED_ON_MODEL_ERROR = config(
    'FAIL_CLOSED_ON_MODEL_ERROR', default=False, cast=bool
)


class SecurityChecker:
    """Media safety checker with lazy-loaded, thread-safe singleton models."""

    _lock = threading.Lock()
    _nsfw_detector = None
    _ai_image_detector = None
    _ai_video_detector = None
    _ai_audio_detector = None

    # ------------------------------------------------------------------
    # Model loaders (class-level singleton)
    # ------------------------------------------------------------------
    @classmethod
    def _load_image_models(cls):
        with cls._lock:
            if cls._nsfw_detector is None:
                logger.info("Loading NSFW Detector...")
                cls._nsfw_detector = NSFWDetector()
            if cls._ai_image_detector is None:
                logger.info("Loading Image AI Detector...")
                cls._ai_image_detector = load_detector("aeroblade")

    @classmethod
    def _load_video_models(cls):
        with cls._lock:
            if cls._ai_video_detector is None:
                logger.info("Loading Video AI Detector...")
                try:
                    cls._ai_video_detector = load_detector("c2p_clip_deepfake")
                    logger.info("Video AI Detector loaded successfully.")
                except Exception:
                    logger.exception("Failed to load Video AI Detector")
                    cls._ai_video_detector = None

    @classmethod
    def _load_audio_models(cls):
        with cls._lock:
            if cls._ai_audio_detector is None:
                logger.info("Loading Audio AI Detector...")
                try:
                    cls._ai_audio_detector = load_detector("xlsr_sls_deepfake")
                    logger.info("Audio AI Detector loaded successfully.")
                except Exception:
                    logger.exception("Failed to load Audio AI Detector")
                    cls._ai_audio_detector = None

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _is_valid_file(path):
        return bool(path) and os.path.isfile(path)

    # ------------------------------------------------------------------
    # Public checks
    # ------------------------------------------------------------------
    def check_image_safety(self, image_path):
        """Return (is_safe: bool, message: str)."""
        if not self._is_valid_file(image_path):
            return False, "Invalid image file path."

        try:
            self._load_image_models()

            # 1. NSFW check
            try:
                with Image.open(image_path) as image:
                    rgb_image = image.convert("RGB")
                    if self._nsfw_detector and self._nsfw_detector.is_nsfw(rgb_image):
                        return False, "Sensitive/NSFW content detected. Upload rejected."
            except (UnidentifiedImageError, OSError):
                logger.exception("Unreadable/corrupt image: %s", image_path)
                return False, "Corrupt or unreadable image file."

            # 2. AI-generated image check
            if self._ai_image_detector is not None:
                result = self._ai_image_detector.predict(image_path)
                label = str(getattr(result, "label", "")).lower()
                confidence = float(getattr(result, "confidence", 0.0) or 0.0)
                logger.debug("Image AI result -> label=%s, confidence=%.4f", label, confidence)

                if label in ("ai", "fake", "generated") and confidence > AI_CONFIDENCE_THRESHOLD:
                    return (
                        False,
                        f"AI-generated image detected "
                        f"(Confidence: {confidence * 100:.1f}%). Analysis not allowed.",
                    )

            return True, "Real image. Ready for analysis."

        except Exception:
            logger.exception("Image security check failed for %s", image_path)
            if FAIL_CLOSED_ON_MODEL_ERROR:
                return False, "Image security check failed. Upload rejected."
            return True, "Security check skipped due to internal error."

    def check_video_safety(self, video_path):
        """Return (is_safe: bool, message: str)."""
        if not self._is_valid_file(video_path):
            return False, "Invalid video file path."

        try:
            self._load_video_models()

            if self._ai_video_detector is not None:
                result = self._ai_video_detector.predict(video_path)
                label = str(getattr(result, "label", "")).lower()
                confidence = float(getattr(result, "confidence", 0.0) or 0.0)
                logger.debug("Video AI result -> label=%s, confidence=%.4f", label, confidence)

                if label in ("ai", "fake", "deepfake") and confidence > AI_CONFIDENCE_THRESHOLD:
                    return False, "AI-generated/Deepfake video detected. Analysis not allowed."
            else:
                logger.warning("Video AI detector not loaded; skipping AI check.")
                if FAIL_CLOSED_ON_MODEL_ERROR:
                    return False, "Video security model unavailable. Upload rejected."

            return True, "Real video. Ready for analysis."

        except Exception:
            logger.exception("Video security check failed for %s", video_path)
            if FAIL_CLOSED_ON_MODEL_ERROR:
                return False, "Video security check failed. Upload rejected."
            return True, "Video security check skipped due to internal error."

    def check_audio_safety(self, audio_path):
        """Return (is_safe: bool, message: str)."""
        if not self._is_valid_file(audio_path):
            return False, "Invalid audio file path."

        try:
            self._load_audio_models()

            if self._ai_audio_detector is not None:
                result = self._ai_audio_detector.predict(audio_path)
                label = str(getattr(result, "label", "")).lower()
                confidence = float(getattr(result, "confidence", 0.0) or 0.0)
                logger.debug("Audio AI result -> label=%s, confidence=%.4f", label, confidence)

                if label in ("ai", "fake", "deepfake") and confidence > AI_CONFIDENCE_THRESHOLD:
                    return False, "AI-generated voice detected. Analysis not allowed."
            else:
                logger.warning("Audio AI detector not loaded; skipping AI check.")
                if FAIL_CLOSED_ON_MODEL_ERROR:
                    return False, "Audio security model unavailable. Upload rejected."

            return True, "Real audio. Ready for analysis."

        except Exception:
            logger.exception("Audio security check failed for %s", audio_path)
            if FAIL_CLOSED_ON_MODEL_ERROR:
                return False, "Audio security check failed. Upload rejected."
            return True, "Audio security check skipped due to internal error."