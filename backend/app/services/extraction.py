"""Lecture du texte des documents : PDF, Word, PowerPoint, Excel, CSV, texte.

Chaque document devient une liste de sections (une page, une diapositive, un groupe de lignes
d'un tableur…) dont l'emplacement sera cité dans les réponses : « page 3 », « feuille Devis »…
"""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".xlsx", ".xlsm", ".csv", ".txt", ".md"}
LEGACY_FORMATS = {
    ".doc": "Ancien format Word (.doc) : enregistre-le en .docx pour qu'il soit lu.",
    ".xls": "Ancien format Excel (.xls) : enregistre-le en .xlsx pour qu'il soit lu.",
    ".ppt": "Ancien format PowerPoint (.ppt) : enregistre-le en .pptx pour qu'il soit lu.",
}
ROWS_PER_SECTION = 25  # lignes de tableur regroupées par passage
MAX_ROWS_PER_SHEET = 20_000


class ExtractionError(Exception):
    pass


@dataclass
class Section:
    location: str  # « page 3 », « diapositive 4 », « feuille Devis, lignes 2 à 26 », « » …
    text: str


@dataclass
class Extracted:
    sections: list[Section]
    page_count: int | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(s.text for s in self.sections if s.text)


def unsupported_reason(extension: str) -> str | None:
    """Raison pour laquelle un fichier ne sera pas lu, ou None s'il est pris en charge."""
    if extension in SUPPORTED_EXTENSIONS:
        return None
    if extension in LEGACY_FORMATS:
        return LEGACY_FORMATS[extension]
    return "Format non pris en charge (formats lus : PDF, Word, PowerPoint, Excel, CSV, texte)."


def _clean(text: str) -> str:
    text = text.replace("\x00", "").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cell(value: object) -> str:
    """Valeur de cellule lisible : dates au format français, pas de « .0 » superflu."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y %H:%M") if (value.hour or value.minute) else value.strftime("%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.2f}".rstrip("0").rstrip(".")
    return str(value).strip()


def rows_to_sections(rows: list[list[str]], label: str) -> list[Section]:
    """Tableau → passages lisibles : chaque ligne reprend les en-têtes de colonnes.

    Ex. : « Fournisseur : Saveurs & Co · Ville : Lyon · Prix/pers. : 48 »
    """
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return []
    header_index = next(
        (i for i, r in enumerate(rows[:10]) if sum(1 for c in r if c) >= 2), None
    )
    sections: list[Section] = []
    if header_index is None:
        lines = [" · ".join(c for c in r if c) for r in rows]
        start = 1
    else:
        header = rows[header_index]
        lines = []
        for r in rows[header_index + 1 :]:
            pairs = []
            for i, value in enumerate(r):
                if not value:
                    continue
                name = header[i] if i < len(header) and header[i] else f"Colonne {i + 1}"
                pairs.append(f"{name} : {value}")
            if pairs:
                lines.append(" · ".join(pairs))
        start = header_index + 2
    for i in range(0, len(lines), ROWS_PER_SECTION):
        block = lines[i : i + ROWS_PER_SECTION]
        first, last = start + i, start + i + len(block) - 1
        sections.append(Section(f"{label}, lignes {first} à {last}".strip(", "), "\n".join(block)))
    return sections


# ---------------------------------------------------------------- formats
def _pdf(path: Path) -> Extracted:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError("PDF protégé par mot de passe.") from exc
    sections = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            text = _clean(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - une page illisible ne bloque pas le reste
            text = ""
        if text:
            sections.append(Section(f"page {number}", text))
    return Extracted(sections, page_count=len(reader.pages))


def _docx(path: Path) -> Extracted:
    import docx
    from docx.table import Table

    document = docx.Document(str(path))
    sections: list[Section] = []
    heading, buffer = "", []

    def flush() -> None:
        if buffer:
            sections.append(Section(heading, _clean("\n".join(buffer))))
            buffer.clear()

    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = [_clean(c.text) for c in row.cells]
                unique = list(dict.fromkeys(c for c in cells if c))  # cellules fusionnées répétées
                if unique:
                    buffer.append(" | ".join(unique))
            continue
        text = _clean(block.text)
        if not text:
            continue
        style = (block.style.name if block.style is not None else "").lower()
        if style.startswith(("heading", "titre", "title")):
            flush()
            heading = f"section « {text[:80]} »"
            buffer.append(f"## {text}")
        else:
            buffer.append(text)
    flush()
    return Extracted(sections)


def _pptx(path: Path) -> Extracted:
    from pptx import Presentation

    presentation = Presentation(str(path))
    sections = []
    for number, slide in enumerate(presentation.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    cells = [_clean(c.text) for c in row.cells]
                    if any(cells):
                        parts.append(" | ".join(c for c in cells if c))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = slide.notes_slide.notes_text_frame.text
            if notes.strip():
                parts.append(f"Notes : {notes}")
        text = _clean("\n".join(parts))
        if text:
            sections.append(Section(f"diapositive {number}", text))
    return Extracted(sections, page_count=len(presentation.slides))


def _xlsx(path: Path) -> Extracted:
    from openpyxl import load_workbook

    workbook = load_workbook(str(path), read_only=True, data_only=True)
    sections: list[Section] = []
    try:
        for sheet in workbook.worksheets:
            rows: list[list[str]] = []
            for i, row in enumerate(sheet.iter_rows(values_only=True)):
                if i >= MAX_ROWS_PER_SHEET:
                    break
                rows.append([_cell(v) for v in row])
            sections += rows_to_sections(rows, f"feuille « {sheet.title} »")
    finally:
        workbook.close()
    return Extracted(sections)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _csv(path: Path) -> Extracted:
    text = _decode(path.read_bytes())
    try:
        dialect = csv.Sniffer().sniff(text[:5000], delimiters=";,\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), dialect)]
    return Extracted(rows_to_sections(rows[:MAX_ROWS_PER_SHEET], ""))


def _text(path: Path) -> Extracted:
    text = _clean(_decode(path.read_bytes()))
    return Extracted([Section("", text)] if text else [])


_READERS = {
    ".pdf": _pdf,
    ".docx": _docx,
    ".pptx": _pptx,
    ".xlsx": _xlsx,
    ".xlsm": _xlsx,
    ".csv": _csv,
    ".txt": _text,
    ".md": _text,
}


def extract(path: Path, extension: str) -> Extracted:
    reader = _READERS.get(extension)
    if reader is None:
        raise ExtractionError(unsupported_reason(extension) or "Format non pris en charge.")
    try:
        return reader(path)
    except ExtractionError:
        raise
    except Exception as exc:  # noqa: BLE001 - fichier corrompu, format inattendu…
        raise ExtractionError(f"Lecture impossible : {exc.__class__.__name__}: {exc}"[:300]) from exc
