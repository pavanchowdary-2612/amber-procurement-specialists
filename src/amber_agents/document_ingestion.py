"""Local, ephemeral text extraction for PDF and XLSX procurement evidence."""
from __future__ import annotations
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from typing import Any
import zipfile

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_PDF_PAGES = 500
MAX_EXTRACTED_CHARS = 2_000_000
MAX_XLSX_UNCOMPRESSED = 80 * 1024 * 1024


def ingest_document(filename: str, content: bytes) -> dict[str, Any]:
    """Extract searchable text with page/row provenance; never persists uploads."""
    if not isinstance(content, bytes) or not content:
        raise ValueError("Upload is empty")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("File exceeds 15 MB limit")
    name = PurePosixPath(str(filename).replace("\\", "/")).name
    suffix = PurePosixPath(name).suffix.casefold()
    if suffix not in {".pdf", ".xlsx"}:
        raise ValueError("Only PDF and XLSX files are supported")
    digest = sha256(content).hexdigest()
    document_id = f"upload:{digest[:16]}:{name}"
    if suffix == ".pdf":
        try:
            import pymupdf as fitz
        except ImportError as exc:
            raise RuntimeError("PDF support is optional; install with pip install -e '.[ingestion]'") from exc
        try:
            doc = fitz.open(stream=content, filetype="pdf")
        except Exception as exc:
            raise ValueError("Could not read PDF; it may be corrupt or encrypted") from exc
        with doc:
            if doc.is_encrypted:
                raise ValueError("Encrypted PDFs are not supported")
            if len(doc) > MAX_PDF_PAGES:
                raise ValueError("PDF exceeds 500-page limit")
            page_count = len(doc)
            pages = []
            total_chars = 0
            for index, page in enumerate(doc):
                text = page.get_text("text", sort=True).strip()
                total_chars += len(text)
                if total_chars > MAX_EXTRACTED_CHARS:
                    raise ValueError("Extracted text exceeds 2 million characters")
                if text:
                    pages.append({"location": f"Page {index + 1}", "text": text})
        return {"document": document_id, "sha256": digest, "format": "pdf", "pages": pages,
            "page_count": page_count, "nonempty_pages": len(pages), "persisted": False,
            "limitations": ["Text layer extraction only; scanned pages need OCR and are not interpreted.", "Extraction does not map values into the procurement package schema; a reviewer must normalize and verify records."]}

    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            infos = archive.infolist()
            if len(infos) > 10000 or sum(i.file_size for i in infos) > MAX_XLSX_UNCOMPRESSED:
                raise ValueError("XLSX archive exceeds safety limits")
    except zipfile.BadZipFile as exc:
        raise ValueError("Could not read XLSX; file is corrupt or unsupported") from exc
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("XLSX support is optional; install with pip install -e '.[ingestion]'") from exc
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("Could not parse XLSX workbook") from exc
    sheets = []
    total_chars = 0
    try:
        for worksheet in workbook.worksheets:
            rows = []
            for row_number, cells in enumerate(worksheet.iter_rows(), start=1):
                values = [{"cell": cell.coordinate, "value": str(cell.value)} for cell in cells if cell.value is not None]
                if not values:
                    continue
                total_chars += sum(len(item["value"]) for item in values)
                if total_chars > MAX_EXTRACTED_CHARS:
                    raise ValueError("Extracted text exceeds 2 million characters")
                rows.append({"location": f"Sheet {worksheet.title!r}, row {row_number}", "cells": values})
            sheets.append({"name": worksheet.title, "rows": rows})
    finally:
        workbook.close()
    return {"document": document_id, "sha256": digest, "format": "xlsx", "sheets": sheets,
        "sheet_count": len(sheets), "row_count": sum(len(s["rows"]) for s in sheets), "persisted": False,
        "limitations": ["Formula cells return cached values only; formulas are not recalculated.", "Extraction does not map values into the procurement package schema; a reviewer must normalize and verify records."]}
