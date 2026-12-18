import logging
import os
import shutil
import tempfile

import cv2
import librosa
from decouple import config

from .model_loader import get_whisper_model, get_yolo_model

logger = logging.getLogger(__name__)

# Cap video audio transcription duration to avoid OOM
VIDEO_TRANSCRIBE_MAX_SECONDS = config(
    'VIDEO_TRANSCRIBE_MAX_SECONDS', default=120, cast=int
)

try:
    from ultralytics import YOLO  # noqa: F401
    YOLO_AVAILABLE = True
except ImportError:
    YOLO_AVAILABLE = False

try:
    import whisper  # noqa: F401
    WHISPER_AVAILABLE = True
except ImportError:
    WHISPER_AVAILABLE = False


class VideoAnalyzer:
    def __init__(self, video_path):
        self.video_path = video_path

    def get_basic_info(self):
        cap = None
        try:
            cap = cv2.VideoCapture(self.video_path)
            if not cap.isOpened():
                return {'error': 'Unable to open video file'}

            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            duration = frame_count / fps if fps > 0 else 0

            return {
                'file_name': os.path.basename(self.video_path),
                'size_kb': round(
                    os.path.getsize(self.video_path) / 1024, 2
                ),
                'format': os.path.splitext(self.video_path)[1]
                .replace('.', '')
                .upper(),
                'duration_sec': round(duration, 2),
                'fps': round(fps, 2),
                'frame_count': frame_count,
                'resolution': f"{width} × {height}",
            }
        except Exception:
            logger.exception(
                "Video basic info failed for %s", self.video_path
            )
            return {'error': 'Unable to read video metadata'}
        finally:
            if cap is not None:
                cap.release()

    def extract_frames(self, num_frames=5):
        """Extract frames into a unique per-run temp dir."""
        cap = None
        try:
            cap = cv2.VideoCapture(self.video_path)
            if not cap.isOpened():
                return []

            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total_frames == 0:
                return []

            fps = cap.get(cv2.CAP_PROP_FPS) or 0
            step = max(1, total_frames // num_frames)
            frame_indices = [
                i * step
                for i in range(num_frames)
                if i * step < total_frames
            ]

            tmp_dir = tempfile.mkdtemp(prefix='bsp_frames_')
            frames = []
            for idx in frame_indices:
                cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ret, frame = cap.read()
                if ret:
                    temp_path = os.path.join(tmp_dir, f"frame_{idx}.jpg")
                    cv2.imwrite(temp_path, frame)
                    frames.append({
                        'index': idx,
                        'path': temp_path,
                        'timestamp': round(
                            idx / max(1, fps), 2
                        ),
                    })

            if not frames:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            return frames
        except Exception:
            logger.exception(
                "Frame extraction failed for %s", self.video_path
            )
            return []
        finally:
            if cap is not None:
                cap.release()

    def detect_objects_in_frames(self):
        if not YOLO_AVAILABLE:
            return {'error': 'YOLO not installed', 'detections': []}

        frames = self.extract_frames(num_frames=5)
        if not frames:
            return {'error': 'Could not extract frames', 'detections': []}

        tmp_dir = os.path.dirname(frames[0]['path'])
        try:
            model = get_yolo_model()
            all_detections = []

            for frame_info in frames:
                results = model(frame_info['path'])
                frame_objects = []
                for r in results:
                    for box in r.boxes:
                        cls = int(box.cls[0])
                        conf = float(box.conf[0])
                        label = model.names[cls]
                        if conf > 0.4:
                            frame_objects.append({
                                'label': label,
                                'confidence': round(conf * 100, 2),
                            })

                all_detections.append({
                    'timestamp': frame_info['timestamp'],
                    'frame_index': frame_info['index'],
                    'objects': frame_objects,
                    'count': len(frame_objects),
                })

            all_labels = [
                obj['label']
                for d in all_detections
                for obj in d['objects']
            ]
            unique_objects = sorted(set(all_labels))

            return {
                'detections': all_detections,
                'unique_objects': unique_objects,
                'total_unique': len(unique_objects),
            }
        except Exception:
            logger.exception(
                "Video object detection failed for %s", self.video_path
            )
            return {'error': 'Video detection failed', 'detections': []}
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def transcribe_audio(self):
        if not WHISPER_AVAILABLE:
            return {'error': 'Whisper not installed', 'text': ''}

        try:
            audio_data, sr = librosa.load(
                self.video_path,
                sr=16000,
                mono=True,
                duration=VIDEO_TRANSCRIBE_MAX_SECONDS,
            )
            model = get_whisper_model()
            result = model.transcribe(audio_data, fp16=False)
            text = result.get('text', '').strip()
            language = result.get('language', 'unknown')

            return {
                'text': text,
                'language': language,
                'word_count': len(text.split()),
            }
        except Exception:
            logger.exception(
                "Video audio transcription failed for %s", self.video_path
            )
            return {'error': 'Transcription failed', 'text': ''}

    def get_analysis(self):
        return {
            'basic': self.get_basic_info(),
            'detections': self.detect_objects_in_frames(),
            'transcription': self.transcribe_audio(),
        }