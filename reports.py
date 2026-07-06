"""Генерация отчётов по истории обработки: PDF (reportlab) и Excel (openpyxl)."""

import io
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

COLUMNS = ["№", "Дата и время", "Файл", "Тип", "Модель",
           "Порог", "Время, с", "Объектов", "Найденные классы"]


def _summarize_classes(record: dict) -> str:
    """Возвращает строку вида 'person: 3, car: 1' для записи истории."""
    detections = record["detections"]
    if record["media_type"] == "video":
        per_class = detections.get("max_per_class", {})
    else:
        per_class = Counter(d["class"] for d in detections)
    if not per_class:
        return "—"
    return ", ".join(f"{name}: {count}" for name, count in sorted(per_class.items()))


def _record_rows(records: list[dict]) -> list[list]:
    rows = []
    for record in records:
        rows.append([
            record["id"],
            record["timestamp"].replace("T", " "),
            record["filename"],
            "видео" if record["media_type"] == "video" else "изображение",
            record["model"],
            record["confidence"],
            record["processing_time"],
            record["objects_count"],
            _summarize_classes(record),
        ])
    return rows


# --- PDF -------------------------------------------------------------------

def _register_cyrillic_font() -> str:
    """Регистрирует TTF-шрифт с поддержкой кириллицы.

    Стандартные шрифты reportlab (Helvetica) не содержат кириллицу,
    поэтому берём DejaVuSans из matplotlib (ставится вместе с ultralytics)
    или системный шрифт macOS/Linux/Windows.
    """
    candidates = []
    try:
        import matplotlib
        candidates.append(Path(matplotlib.get_data_path()) / "fonts/ttf/DejaVuSans.ttf")
    except ImportError:
        pass
    candidates += [
        Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
    ]
    for path in candidates:
        if path.exists():
            pdfmetrics.registerFont(TTFont("AppFont", str(path)))
            return "AppFont"
    return "Helvetica"  # запасной вариант без кириллицы


def build_pdf_report(records: list[dict], generated_at: str) -> io.BytesIO:
    font = _register_cyrillic_font()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4),
        leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm,
    )

    title_style = ParagraphStyle("Title", fontName=font, fontSize=16, spaceAfter=4)
    meta_style = ParagraphStyle("Meta", fontName=font, fontSize=9,
                                textColor=colors.grey, spaceAfter=10)
    cell_style = ParagraphStyle("Cell", fontName=font, fontSize=8, leading=10)

    total_objects = sum(r["objects_count"] for r in records)
    elements = [
        Paragraph("Отчёт по обработке изображений и видео (YOLOv8)", title_style),
        Paragraph(
            f"Сформирован: {generated_at} · Запросов: {len(records)} · "
            f"Всего обнаружено объектов: {total_objects}",
            meta_style,
        ),
        Spacer(1, 2 * mm),
    ]

    # Paragraph интерпретирует mini-XML, поэтому значения экранируем
    data = [COLUMNS] + [
        [Paragraph(escape(str(value)), cell_style) for value in row]
        for row in _record_rows(records)
    ]
    table = Table(
        data, repeatRows=1,
        colWidths=[10 * mm, 32 * mm, 48 * mm, 26 * mm, 24 * mm,
                   14 * mm, 18 * mm, 20 * mm, 81 * mm],
    )
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTSIZE", (0, 0), (-1, 0), 9),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c3e50")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f6fa")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b0bec5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    elements.append(table)

    doc.build(elements)
    buffer.seek(0)
    return buffer


# --- Excel -----------------------------------------------------------------

def build_excel_report(records: list[dict], generated_at: str) -> io.BytesIO:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "История обработки"

    sheet["A1"] = "Отчёт по обработке изображений и видео (YOLOv8)"
    sheet["A1"].font = Font(bold=True, size=14)
    sheet["A2"] = f"Сформирован: {generated_at}"
    sheet["A2"].font = Font(color="808080")

    header_row = 4
    header_fill = PatternFill("solid", fgColor="2C3E50")
    for col, name in enumerate(COLUMNS, start=1):
        cell = sheet.cell(row=header_row, column=col, value=name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for row_offset, row in enumerate(_record_rows(records), start=1):
        for col, value in enumerate(row, start=1):
            sheet.cell(row=header_row + row_offset, column=col, value=value)

    widths = [6, 20, 32, 14, 14, 8, 10, 10, 45]
    for col, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)

    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer
