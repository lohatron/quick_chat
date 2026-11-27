"""Создание и чтение офисных документов внутри workspace пользователя."""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from services.file_workspace import _safe_path, _user_root, _check_workspace_budget, MAX_SEND_FILE_BYTES


def _save_bytes(user_id: int, path: str, data: bytes, overwrite: bool = False) -> dict[str, Any]:
    if not isinstance(data, (bytes, bytearray)) or not data:
        return {"ok": False, "error": "Генератор вернул пустой файл."}
    if len(data) > MAX_SEND_FILE_BYTES:
        return {"ok": False, "error": f"Файл превышает лимит {MAX_SEND_FILE_BYTES // (1024 * 1024)} МБ."}
    target = _safe_path(user_id, path, create_parent=True)
    if target.exists() and (not overwrite or not target.is_file()):
        return {"ok": False, "error": "Файл уже существует или путь занят папкой."}
    old_size = target.stat().st_size if target.is_file() else 0
    _check_workspace_budget(user_id, len(data), replacing_bytes=old_size)
    temp = target.with_name(f".{target.name}.{__import__('uuid').uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            __import__("os").fsync(stream.fileno())
        __import__("os").replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return {"ok": True, "path": target.relative_to(_user_root(user_id)).as_posix(),
            "bytes": len(data), "message": "Офисный файл создан."}


def create_word_document(user_id: int, path: str, title: str, paragraphs: list,
                         table_headers: list | None = None, table_rows: list | None = None) -> dict[str, Any]:
    if not path.lower().endswith(".docx"):
        return {"ok": False, "error": "Для Word-документа используй расширение .docx."}
    if not isinstance(paragraphs, list) or len(paragraphs) > 300:
        return {"ok": False, "error": "Нужно передать массив paragraphs (не более 300 пунктов)."}
    try:
        from docx import Document
        from docx.shared import Pt
        doc = Document()
        styles = doc.styles
        styles["Normal"].font.name = "Arial"
        styles["Normal"].font.size = Pt(11)
        if title:
            doc.add_heading(str(title)[:200], level=0)
        for raw in paragraphs:
            line = str(raw)[:5000]
            if line.startswith("### "):
                doc.add_heading(line[4:], level=3)
            elif line.startswith("## "):
                doc.add_heading(line[3:], level=2)
            elif line.startswith("# "):
                doc.add_heading(line[2:], level=1)
            elif line.startswith(("- ", "• ")):
                doc.add_paragraph(line[2:], style="List Bullet")
            elif re.match(r"^\d+[.)]\s+", line):
                doc.add_paragraph(re.sub(r"^\d+[.)]\s+", "", line), style="List Number")
            elif line.strip():
                doc.add_paragraph(line)
            else:
                doc.add_paragraph("")
        if table_headers:
            if not isinstance(table_headers, list) or not 1 <= len(table_headers) <= 12:
                return {"ok": False, "error": "Таблица Word: от 1 до 12 столбцов."}
            rows = table_rows or []
            if not isinstance(rows, list) or len(rows) > 300:
                return {"ok": False, "error": "Таблица Word: не более 300 строк."}
            table = doc.add_table(rows=1, cols=len(table_headers))
            table.style = "Table Grid"
            for cell, value in zip(table.rows[0].cells, table_headers):
                cell.text = str(value)[:300]
            for row in rows:
                if not isinstance(row, (list, tuple)) or len(row) != len(table_headers):
                    return {"ok": False, "error": "Каждая строка Word-таблицы должна совпадать по числу ячеек с заголовками."}
                cells = table.add_row().cells
                for cell, value in zip(cells, row):
                    cell.text = str(value)[:1000]
        buffer = io.BytesIO()
        doc.save(buffer)
        result = _save_bytes(user_id, path, buffer.getvalue())
        if result.get("ok"):
            result["paragraphs"] = len(paragraphs)
            result["table_rows"] = len(table_rows or [])
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен python-docx. Выполни pip install -r requirements.txt."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось создать DOCX: {type(exc).__name__}: {exc}"}


def create_excel_workbook(user_id: int, path: str, sheets: list) -> dict[str, Any]:
    if not path.lower().endswith(".xlsx"):
        return {"ok": False, "error": "Для Excel-книги используй расширение .xlsx."}
    if not isinstance(sheets, list) or not 1 <= len(sheets) <= 10:
        return {"ok": False, "error": "Передай от 1 до 10 листов в массиве sheets."}
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
        wb = Workbook()
        first = True
        total_rows = 0
        for spec in sheets:
            if not isinstance(spec, dict):
                return {"ok": False, "error": "Каждый лист должен быть объектом с name, headers и rows."}
            name = re.sub(r"[\\/*?:\[\]]", "_", str(spec.get("name") or "Лист")[:31]) or "Лист"
            ws = wb.active if first else wb.create_sheet()
            first = False
            ws.title = name
            headers = spec.get("headers") or []
            rows = spec.get("rows") or []
            if not isinstance(headers, list) or not 1 <= len(headers) <= 50:
                return {"ok": False, "error": f"Лист {name}: нужно от 1 до 50 заголовков."}
            if not isinstance(rows, list) or len(rows) > 1000:
                return {"ok": False, "error": f"Лист {name}: не более 1000 строк."}
            total_rows += len(rows)
            ws.append([str(x)[:500] for x in headers])
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="24476B")
                cell.alignment = Alignment(wrap_text=True, vertical="center")
            for row in rows:
                if not isinstance(row, (list, tuple)) or len(row) != len(headers):
                    return {"ok": False, "error": f"Лист {name}: каждая строка должна содержать {len(headers)} ячеек."}
                ws.append([value if isinstance(value, (int, float, bool)) or value is None else str(value)[:2000] for value in row])
                for cell in ws[ws.max_row]:
                    if isinstance(cell.value, str) and cell.value.startswith(("=", "+", "-", "@")):
                        cell.data_type = "s"  # пользовательский текст не должен становиться формулой
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for column in ws.columns:
                width = min(42, max(10, max((len(str(c.value or "")) for c in list(column)[:100]), default=10) + 2))
                ws.column_dimensions[get_column_letter(column[0].column)].width = width
        buffer = io.BytesIO()
        wb.save(buffer)
        result = _save_bytes(user_id, path, buffer.getvalue())
        if result.get("ok"):
            result["sheets"] = len(sheets)
            result["rows"] = total_rows
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен openpyxl. Выполни pip install -r requirements.txt."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось создать XLSX: {type(exc).__name__}: {exc}"}


def create_powerpoint(user_id: int, path: str, title: str, slides: list) -> dict[str, Any]:
    if not path.lower().endswith(".pptx"):
        return {"ok": False, "error": "Для презентации PowerPoint используй расширение .pptx."}
    if not isinstance(slides, list) or not 1 <= len(slides) <= 50:
        return {"ok": False, "error": "Презентация должна содержать от 1 до 50 слайдов."}
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        for index, spec in enumerate(slides):
            if not isinstance(spec, dict):
                return {"ok": False, "error": "Каждый слайд должен быть объектом с title и bullets."}
            layout = prs.slide_layouts[0] if index == 0 else prs.slide_layouts[1]
            slide = prs.slides.add_slide(layout)
            slide_title = str(spec.get("title") or (title if index == 0 else f"Слайд {index + 1}"))[:200]
            slide.shapes.title.text = slide_title
            bullets = spec.get("bullets") or []
            if not isinstance(bullets, list) or len(bullets) > 12:
                return {"ok": False, "error": f"Слайд {index + 1}: не более 12 пунктов."}
            if index == 0 and not bullets and title:
                continue
            body = slide.placeholders[1].text_frame
            body.clear()
            for bullet_index, bullet in enumerate(bullets):
                paragraph = body.paragraphs[0] if bullet_index == 0 else body.add_paragraph()
                paragraph.text = str(bullet)[:700]
                paragraph.level = 0
                paragraph.font.size = Pt(22)
        buffer = io.BytesIO()
        prs.save(buffer)
        result = _save_bytes(user_id, path, buffer.getvalue())
        if result.get("ok"):
            result["slides"] = len(slides)
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен python-pptx. Выполни pip install -r requirements.txt."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось создать PPTX: {type(exc).__name__}: {exc}"}


def append_word_content(user_id: int, path: str, paragraphs: list,
                        table_headers: list | None = None, table_rows: list | None = None) -> dict[str, Any]:
    target = _safe_path(user_id, path)
    if not target.is_file() or target.suffix.lower() != ".docx":
        return {"ok": False, "error": "Не найден существующий DOCX-файл."}
    if not isinstance(paragraphs, list) or len(paragraphs) > 300:
        return {"ok": False, "error": "Можно добавить не более 300 абзацев."}
    try:
        from docx import Document
        doc = Document(target)
        for raw in paragraphs:
            line = str(raw)[:5000]
            if line.startswith("### "):
                doc.add_heading(line[4:], level=3)
            elif line.startswith("## "):
                doc.add_heading(line[3:], level=2)
            elif line.startswith("# "):
                doc.add_heading(line[2:], level=1)
            elif line.startswith(("- ", "• ")):
                doc.add_paragraph(line[2:], style="List Bullet")
            elif re.match(r"^\d+[.)]\s+", line):
                doc.add_paragraph(re.sub(r"^\d+[.)]\s+", "", line), style="List Number")
            else:
                doc.add_paragraph(line)
        if table_headers:
            if not isinstance(table_headers, list) or not 1 <= len(table_headers) <= 12:
                return {"ok": False, "error": "Таблица Word: от 1 до 12 столбцов."}
            rows = table_rows or []
            if not isinstance(rows, list) or len(rows) > 300:
                return {"ok": False, "error": "Таблица Word: не более 300 строк."}
            table = doc.add_table(rows=1, cols=len(table_headers))
            table.style = "Table Grid"
            for cell, value in zip(table.rows[0].cells, table_headers):
                cell.text = str(value)[:300]
            for row in rows:
                if not isinstance(row, (list, tuple)) or len(row) != len(table_headers):
                    return {"ok": False, "error": "Строки таблицы должны совпадать по числу ячеек с заголовками."}
                for cell, value in zip(table.add_row().cells, row):
                    cell.text = str(value)[:1000]
        buffer = io.BytesIO()
        doc.save(buffer)
        result = _save_bytes(user_id, path, buffer.getvalue(), overwrite=True)
        if result.get("ok"):
            result["appended_paragraphs"] = len(paragraphs)
            result["appended_table_rows"] = len(table_rows or [])
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен python-docx."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось обновить DOCX: {type(exc).__name__}: {exc}"}


def update_excel_cells(user_id: int, path: str, updates: list, sheet_name: str = "") -> dict[str, Any]:
    target = _safe_path(user_id, path)
    if not target.is_file() or target.suffix.lower() != ".xlsx":
        return {"ok": False, "error": "Не найден существующий XLSX-файл."}
    if not isinstance(updates, list) or not 1 <= len(updates) <= 500:
        return {"ok": False, "error": "Нужно передать от 1 до 500 обновлений ячеек."}
    try:
        from openpyxl import load_workbook
        wb = load_workbook(target)
        if sheet_name:
            if sheet_name not in wb.sheetnames:
                return {"ok": False, "error": f"Лист {sheet_name!r} не найден."}
            ws = wb[sheet_name]
        else:
            ws = wb.active
        applied = 0
        for update in updates:
            if not isinstance(update, dict):
                return {"ok": False, "error": "Каждое обновление должно содержать cell и value."}
            coordinate = str(update.get("cell", "")).upper()
            if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", coordinate):
                return {"ok": False, "error": f"Недопустимый адрес ячейки: {coordinate!r}."}
            cell = ws[coordinate]
            if "formula" in update:
                formula = update.get("formula")
                if (not isinstance(formula, str) or not formula.startswith("=")
                        or len(formula) > 500
                        or any(token in formula.upper() for token in ("WEBSERVICE(", "HYPERLINK(", "DDE(", "CALL(", "HTTP://", "HTTPS://", "["))):
                    return {"ok": False, "error": f"Формула для {coordinate} недопустима; разрешены только короткие локальные формулы Excel."}
                cell.value = formula
            else:
                value = update.get("value", "")
                if isinstance(value, str):
                    value = value[:2000]
                cell.value = value
                if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                    cell.data_type = "s"  # обычный пользовательский текст не становится формулой
            applied += 1
        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()
        sheet_label = ws.title
        result = _save_bytes(user_id, path, buffer.getvalue(), overwrite=True)
        if result.get("ok"):
            result["updated_cells"] = applied
            result["sheet"] = sheet_label
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен openpyxl."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось обновить XLSX: {type(exc).__name__}: {exc}"}


def append_powerpoint_slides(user_id: int, path: str, slides: list) -> dict[str, Any]:
    target = _safe_path(user_id, path)
    if not target.is_file() or target.suffix.lower() != ".pptx":
        return {"ok": False, "error": "Не найден существующий PPTX-файл."}
    if not isinstance(slides, list) or not 1 <= len(slides) <= 30:
        return {"ok": False, "error": "Можно добавить от 1 до 30 слайдов."}
    try:
        from pptx import Presentation
        from pptx.util import Pt
        prs = Presentation(target)
        if len(prs.slides) + len(slides) > 50:
            return {"ok": False, "error": "После добавления в презентации будет больше 50 слайдов."}
        for index, spec in enumerate(slides, 1):
            if not isinstance(spec, dict):
                return {"ok": False, "error": "Каждый слайд должен быть объектом с title и bullets."}
            slide = prs.slides.add_slide(prs.slide_layouts[1])
            slide.shapes.title.text = str(spec.get("title") or f"Добавленный слайд {index}")[:200]
            bullets = spec.get("bullets") or []
            if not isinstance(bullets, list) or len(bullets) > 12:
                return {"ok": False, "error": f"Слайд {index}: не более 12 пунктов."}
            body = slide.placeholders[1].text_frame
            body.clear()
            for bullet_index, bullet in enumerate(bullets):
                paragraph = body.paragraphs[0] if bullet_index == 0 else body.add_paragraph()
                paragraph.text = str(bullet)[:700]
                paragraph.font.size = Pt(22)
        buffer = io.BytesIO()
        prs.save(buffer)
        result = _save_bytes(user_id, path, buffer.getvalue(), overwrite=True)
        if result.get("ok"):
            result["appended_slides"] = len(slides)
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен python-pptx."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось обновить PPTX: {type(exc).__name__}: {exc}"}


def create_pdf(user_id: int, path: str, title: str, paragraphs: list) -> dict[str, Any]:
    if not path.lower().endswith(".pdf"):
        return {"ok": False, "error": "Для PDF используй расширение .pdf."}
    if not isinstance(paragraphs, list) or len(paragraphs) > 300:
        return {"ok": False, "error": "Нужно передать не более 300 абзацев."}
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_LEFT
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from xml.sax.saxutils import escape
        font_candidates = [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        ]
        font_name = "Helvetica"
        for candidate in font_candidates:
            if candidate.is_file():
                pdfmetrics.registerFont(TTFont("QuickChatUnicode", str(candidate)))
                font_name = "QuickChatUnicode"
                break
        styles = getSampleStyleSheet()
        styles["Normal"].fontName = font_name
        styles["Title"].fontName = font_name
        body_style = ParagraphStyle("QuickChatBody", parent=styles["Normal"], fontName=font_name, leading=15, alignment=TA_LEFT, spaceAfter=8)
        story = []
        if title:
            story.append(Paragraph(escape(str(title)), styles["Title"]))
            story.append(Spacer(1, 12))
        for paragraph in paragraphs:
            value = escape(str(paragraph)[:5000]).replace("\n", "<br/>")
            story.append(Paragraph(value or " ", body_style))
        buffer = io.BytesIO()
        SimpleDocTemplate(buffer, pagesize=A4, title=str(title)[:200]).build(story)
        result = _save_bytes(user_id, path, buffer.getvalue())
        if result.get("ok"):
            result["paragraphs"] = len(paragraphs)
            if font_name == "Helvetica":
                result["warning"] = "Не найден Unicode-шрифт; кириллица может отображаться некорректно."
        return result
    except ImportError:
        return {"ok": False, "error": "Не установлен reportlab. Выполни pip install -r requirements.txt."}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось создать PDF: {type(exc).__name__}: {exc}"}


def inspect_office_file(user_id: int, path: str) -> dict[str, Any]:
    target = _safe_path(user_id, path)
    if not target.is_file():
        return {"ok": False, "error": "Файл не найден."}
    if target.stat().st_size > MAX_SEND_FILE_BYTES:
        return {"ok": False, "error": "Файл слишком большой для разбора."}
    suffix = target.suffix.lower()
    try:
        chunks: list[str] = []
        if suffix == ".docx":
            from docx import Document
            doc = Document(target)
            for para in doc.paragraphs:
                if para.text.strip():
                    chunks.append(para.text)
            for table_index, table in enumerate(doc.tables, 1):
                chunks.append(f"[Таблица {table_index}]")
                for row in table.rows[:100]:
                    chunks.append(" | ".join(cell.text.replace("\n", " / ") for cell in row.cells))
        elif suffix == ".xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(target, read_only=True, data_only=False)
            for ws in wb.worksheets[:10]:
                chunks.append(f"[Лист: {ws.title}]")
                for row in ws.iter_rows(min_row=1, max_row=501, values_only=True):
                    chunks.append(" | ".join("" if value is None else str(value)[:500] for value in row[:50]))
            wb.close()
        elif suffix == ".pptx":
            from pptx import Presentation
            prs = Presentation(target)
            for slide_index in range(min(50, len(prs.slides))):
                slide = prs.slides[slide_index]
                index = slide_index + 1
                chunks.append(f"[Слайд {index}]")
                for shape in slide.shapes:
                    if getattr(shape, "has_text_frame", False) and shape.text.strip():
                        chunks.append(shape.text)
                    if getattr(shape, "has_table", False):
                        for row in shape.table.rows[:50]:
                            chunks.append(" | ".join(cell.text for cell in row.cells))
        elif suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(target))
            for index, page in enumerate(reader.pages[:50], 1):
                chunks.append(f"[Страница {index}]")
                chunks.append(page.extract_text() or "[На странице не обнаружен извлекаемый текст]")
        else:
            return {"ok": False, "error": "Поддерживаются .docx, .xlsx, .pptx и .pdf."}
        content = "\n".join(chunks)
        truncated = len(content) > 30000
        return {"ok": True, "path": path, "format": suffix[1:].upper(),
                "content": content[:30000], "truncated": truncated,
                "note": "Вывод ограничен 30 000 символами." if truncated else None}
    except ImportError as exc:
        return {"ok": False, "error": f"Не установлена библиотека для формата {suffix}: {exc}"}
    except Exception as exc:
        return {"ok": False, "error": f"Не удалось прочитать офисный файл: {type(exc).__name__}: {exc}"}
