"""История запросов: хранение результатов обработки в SQLite."""

import contextlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path


class Database:
    """Простое хранилище истории обработки в SQLite.

    Соединение открывается и закрывается на каждый запрос — это безопасно
    для многопоточного dev-сервера Flask.
    """

    def __init__(self, path: Path):
        self.path = str(path)
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self):
        """Контекстный менеджер: транзакция + гарантированное закрытие."""
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    model TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    processing_time REAL NOT NULL,
                    objects_count INTEGER NOT NULL,
                    detections TEXT NOT NULL
                )
            """)

    def add_record(self, filename: str, media_type: str, model: str,
                   confidence: float, processing_time: float,
                   objects_count: int, detections: dict | list) -> int:
        """Сохраняет запись. Формат `detections` зависит от media_type:
        для изображения — список боксов, для видео — словарь статистики."""
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO requests
                   (timestamp, filename, media_type, model, confidence,
                    processing_time, objects_count, detections)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(timespec="seconds"),
                    filename,
                    media_type,
                    model,
                    confidence,
                    round(processing_time, 3),
                    objects_count,
                    json.dumps(detections, ensure_ascii=False),
                ),
            )
            return cursor.lastrowid

    def get_records(self, limit: int | None = None) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM requests ORDER BY id DESC LIMIT ?",
                (limit if limit is not None else -1,),  # -1 в SQLite = без лимита
            ).fetchall()
        records = []
        for row in rows:
            record = dict(row)
            record["detections"] = json.loads(record["detections"])
            records.append(record)
        return records
