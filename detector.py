"""Интеграция с нейросетью YOLOv8: детекция объектов на изображениях и видео.

Модель yolov8n.pt загружается автоматически при первом запуске
(скачивается с GitHub-релизов ultralytics).
"""

import os
import shutil
import subprocess
import tempfile
import threading
from collections import Counter
from pathlib import Path

import cv2
from ultralytics import YOLO


class Detector:
    """Обёртка над предобученной моделью YOLOv8 (детекция, 80 классов COCO)."""

    def __init__(self, model_name: str = "yolov8n.pt"):
        self.model_name = model_name
        self.model = YOLO(model_name)
        self.class_names = self.model.names
        # dev-сервер Flask многопоточный, а инференс модели не потокобезопасен
        self._lock = threading.Lock()

    def _predict(self, image, confidence: float):
        with self._lock:
            return self.model(image, conf=confidence, verbose=False)[0]

    def process_image(self, image, confidence: float = 0.25):
        """Прогоняет изображение (numpy BGR) через модель.

        Возвращает (аннотированное изображение, список детекций).
        """
        result = self._predict(image, confidence)
        annotated = result.plot()

        detections = []
        for box in result.boxes:
            detections.append({
                "class": self.class_names[int(box.cls)],
                "confidence": round(float(box.conf), 3),
                "box": [round(v, 1) for v in box.xyxy[0].tolist()],
            })
        return annotated, detections

    def process_video(self, src_path: Path, dst_path: Path, confidence: float = 0.25):
        """Покадрово обрабатывает видео и сохраняет аннотированную копию.

        Возвращает статистику: число кадров, максимум одновременно видимых
        объектов (в одном кадре) и максимум по каждому классу отдельно.
        """
        cap = cv2.VideoCapture(str(src_path))
        if not cap.isOpened():
            raise ValueError("Не удалось открыть видеофайл")

        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        tmp_fd, tmp_name = tempfile.mkstemp(suffix=".mp4")
        os.close(tmp_fd)
        tmp_path = Path(tmp_name)
        writer = cv2.VideoWriter(
            str(tmp_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
        )

        frames = 0
        max_simultaneous = 0
        max_per_class: Counter = Counter()
        try:
            if not writer.isOpened():
                raise ValueError("Не удалось прочитать параметры видео (файл повреждён?)")
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                result = self._predict(frame, confidence)
                writer.write(result.plot())
                frames += 1
                max_simultaneous = max(max_simultaneous, len(result.boxes))

                frame_classes = Counter(
                    self.class_names[int(box.cls)] for box in result.boxes
                )
                for name, count in frame_classes.items():
                    max_per_class[name] = max(max_per_class[name], count)
            if frames == 0:
                raise ValueError("Видео не содержит читаемых кадров")
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        finally:
            cap.release()
            writer.release()

        self._finalize_video(tmp_path, dst_path)
        return {
            "frames": frames,
            "max_simultaneous": max_simultaneous,
            "max_per_class": dict(max_per_class),
        }

    @staticmethod
    def _finalize_video(tmp_path: Path, dst_path: Path):
        """Перекодирует видео в H.264 (для воспроизведения в браузере),
        если в системе установлен ffmpeg; иначе оставляет mp4v."""
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            proc = subprocess.run(
                [ffmpeg, "-y", "-i", str(tmp_path), "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst_path)],
                capture_output=True,
            )
            if proc.returncode == 0:
                tmp_path.unlink(missing_ok=True)
                return
        shutil.move(str(tmp_path), str(dst_path))
