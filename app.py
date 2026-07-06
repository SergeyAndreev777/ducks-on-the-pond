"""Веб-приложение для детекции объектов на фото и видео (Flask + YOLOv8).

Запуск:
    flask run            (или python app.py)
Откройте в браузере: http://localhost:5000
"""

import os
import time
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, jsonify, render_template, request, send_file, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

from database import Database
from detector import Detector
from reports import build_excel_report, build_pdf_report

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
RESULT_DIR = BASE_DIR / "static" / "results"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
RESULT_DIR.mkdir(parents=True, exist_ok=True)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}

MODEL_NAME = "yolov8n.pt"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024  # 200 МБ

detector = Detector(MODEL_NAME)
db = Database(BASE_DIR / "history.db")


@app.get("/")
def index():
    return render_template("index.html", model_name=MODEL_NAME)


@app.post("/process")
def process():
    file = request.files.get("file")
    if file is None or not file.filename:
        return jsonify(error="Файл не выбран"), 400

    try:
        confidence = float(request.form.get("confidence", 0.25))
    except ValueError:
        return jsonify(error="Некорректный порог уверенности"), 400
    confidence = min(max(confidence, 0.05), 0.95)

    ext = Path(file.filename).suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        handler, media_type = _process_image, "image"
    elif ext in VIDEO_EXTENSIONS:
        handler, media_type = _process_video, "video"
    else:
        return jsonify(
            error=f"Неподдерживаемый формат «{ext}». "
                  f"Изображения: {', '.join(sorted(IMAGE_EXTENSIONS))}; "
                  f"видео: {', '.join(sorted(VIDEO_EXTENSIONS))}"
        ), 400

    started = time.perf_counter()
    try:
        result_name, objects_count, detections, per_class, extra = handler(
            file, ext, confidence
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    processing_time = round(time.perf_counter() - started, 3)

    record_id = db.add_record(
        filename=secure_filename(file.filename) or f"upload{ext}",
        media_type=media_type,
        model=MODEL_NAME,
        confidence=confidence,
        processing_time=processing_time,
        objects_count=objects_count,
        detections=detections,
    )

    return jsonify(
        id=record_id,
        media_type=media_type,
        result_url=url_for("static", filename=f"results/{result_name}"),
        count=objects_count,
        classes=per_class,
        processing_time=processing_time,
        **extra,
    )


def _process_image(file, _ext, confidence):
    data = file.read()
    if not data:
        raise ValueError("Загружен пустой файл")
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Не удалось прочитать изображение")

    annotated, detections = detector.process_image(image, confidence)
    result_name = f"{uuid.uuid4().hex[:12]}.jpg"
    cv2.imwrite(str(RESULT_DIR / result_name), annotated)

    per_class = dict(Counter(d["class"] for d in detections))
    return result_name, len(detections), detections, per_class, {}


def _process_video(file, ext, confidence):
    src_path = UPLOAD_DIR / f"{uuid.uuid4().hex[:12]}{ext}"
    file.save(src_path)
    result_name = f"{uuid.uuid4().hex[:12]}.mp4"
    try:
        stats = detector.process_video(src_path, RESULT_DIR / result_name, confidence)
    finally:
        src_path.unlink(missing_ok=True)

    # Для видео считаем максимум объектов, одновременно видимых в одном кадре
    objects_count = stats["max_simultaneous"]
    per_class = stats["max_per_class"]
    return result_name, objects_count, stats, per_class, {"frames": stats["frames"]}


@app.get("/history")
def history():
    records = db.get_records(limit=100)
    for record in records:
        record.pop("detections", None)  # в таблице истории детали не нужны
    return jsonify(records=records)


@app.get("/report/pdf")
def report_pdf():
    generated_at = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    buffer = build_pdf_report(db.get_records(), generated_at)
    return send_file(
        buffer, mimetype="application/pdf", as_attachment=True,
        download_name="detection_report.pdf",
    )


@app.get("/report/excel")
def report_excel():
    generated_at = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    buffer = build_excel_report(db.get_records(), generated_at)
    return send_file(
        buffer,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name="detection_report.xlsx",
    )


@app.errorhandler(413)
def too_large(_):
    return jsonify(error="Файл слишком большой (максимум 200 МБ)"), 413


@app.errorhandler(Exception)
def internal_error(exc):
    """Любая необработанная ошибка возвращается фронтенду как JSON, а не HTML."""
    if isinstance(exc, HTTPException):
        return exc
    app.logger.exception("Необработанная ошибка при обработке запроса")
    return jsonify(error="Внутренняя ошибка сервера при обработке файла"), 500


if __name__ == "__main__":
    # На macOS порт 5000 бывает занят AirPlay Receiver — можно задать PORT=5001.
    # Для доступа из локальной сети запустите с HOST=0.0.0.0
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", 5000)),
        debug=False,
    )
