"""Excel à partir de Markdown : un tableau = une feuille, de vrais nombres, des totaux calculés.

- chaque tableau devient une feuille, nommée d'après le titre qui le précède ;
- « 12 000 € », « 8 500,50 », « 15 % » deviennent des nombres (avec leur format d'affichage),
  utilisables dans des calculs ;
- une ligne dont la 1re cellule commence par « Total » reçoit des formules SOMME() sur les colonnes
  de nombres (le total suit si l'utilisateur modifie une ligne) ;
- en-tête aux couleurs de l'agence, filtres, 1re ligne figée, largeurs de colonnes ajustées ;
- le texte hors tableaux (introduction, remarques) va dans une feuille « Notes ».
"""

import io
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.services.export import Block, ExportDoc

NUMBER = re.compile(r"^([-+]?)\s*([\d\s  .,]*\d)\s*(€|EUR|%|k€)?$", re.IGNORECASE)
FORBIDDEN = re.compile(r"[\[\]:*?/\\]")  # caractères refusés dans un nom de feuille
THIN = Side(style="thin", color="D1D5DB")


def to_number(text: str) -> tuple[float, str] | None:
    """« 12 000 € » -> (12000, format euro) ; None si ce n'est pas un nombre."""
    match = NUMBER.match(text.strip())
    if not match:
        return None
    sign, digits, unit = match.groups()
    digits = re.sub(r"[\s  ]", "", digits)
    if "," in digits and "." in digits:  # 1.234,56 (fr) ou 1,234.56 (en) : le dernier est décimal
        decimal = "," if digits.rfind(",") > digits.rfind(".") else "."
        digits = digits.replace("." if decimal == "," else ",", "").replace(decimal, ".")
    elif "," in digits:
        head, _, tail = digits.rpartition(",")
        digits = digits.replace(",", "") if len(tail) == 3 and head.isdigit() and len(head) <= 3 else digits.replace(",", ".")
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    try:
        value = float(sign + digits)
    except ValueError:
        return None
    unit = (unit or "").lower()
    if unit == "%":
        return value / 100, "0.##%"
    if unit == "k€":
        return value * 1000, '#,##0 "€"'
    if unit in ("€", "eur"):
        return value, '#,##0.00 "€"' if value % 1 else '#,##0 "€"'
    return value, "#,##0.##" if value % 1 else "#,##0"


def sheet_title(text: str, used: set[str]) -> str:
    base = FORBIDDEN.sub(" ", text).strip()[:28] or "Tableau"
    title, n = base, 2
    while title.lower() in used:
        title, n = f"{base[:25]} ({n})", n + 1
    used.add(title.lower())
    return title


def write_table(ws: Worksheet, rows: list[list[str]], color: str, font: str | None = None) -> None:
    fill = PatternFill("solid", fgColor=color.lstrip("#").upper())
    width = max(len(r) for r in rows)
    numeric_cols: set[int] = set()
    for r, row in enumerate(rows, start=1):
        is_total = r > 2 and bool(row) and row[0].strip().lower().startswith("total")
        for c in range(1, width + 1):
            text = row[c - 1] if c - 1 < len(row) else ""
            cell = ws.cell(row=r, column=c)
            cell.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
            if r == 1:
                cell.value = text
                cell.font = Font(bold=True, color="FFFFFF", name=font)
                cell.fill = fill
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                continue
            number = to_number(text) if text else None
            if is_total and c > 1 and (number is not None or not text) and c in numeric_cols:
                letter = get_column_letter(c)
                cell.value = f"=SUM({letter}2:{letter}{r - 1})"  # le total suit les modifications
                cell.number_format = ws.cell(row=r - 1, column=c).number_format
            elif number is not None:
                cell.value, cell.number_format = number
                numeric_cols.add(c)
            else:
                cell.value = text
                cell.alignment = Alignment(vertical="top", wrap_text=len(text) > 60)
            if is_total or font:
                cell.font = Font(bold=is_total, name=font)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(width)}{len(rows)}"
    for c in range(1, width + 1):
        longest = max((len(row[c - 1]) for row in rows if c - 1 < len(row)), default=8)
        ws.column_dimensions[get_column_letter(c)].width = min(max(longest + 3, 10), 60)


def render_xlsx(doc: ExportDoc, items: list[Block]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    used: set[str] = set()
    notes: list[Block] = []
    heading = doc.title
    for block in items:
        if block.kind == "heading":
            heading = block.text
            notes.append(block)
        elif block.kind == "diagram":
            continue  # un schéma n'a pas sa place dans un tableur
        elif block.kind == "table" and len(block.rows) >= 1:
            write_table(wb.create_sheet(sheet_title(heading, used)), block.rows, doc.accent, doc.style.font)
        else:
            notes.append(block)
    text_blocks = [b for b in notes if b.text.strip()]
    if not wb.worksheets or any(b.kind != "heading" for b in text_blocks):
        ws = wb.create_sheet("Notes", 0 if not wb.worksheets else len(wb.worksheets))
        ws["A1"] = doc.title
        ws["A1"].font = Font(bold=True, size=14, color=doc.accent.lstrip("#").upper(), name=doc.style.font)
        ws["A2"] = f"{doc.brand} · {doc.date_label}"
        ws["A2"].font = Font(italic=True, color="6B7280")
        row = 4
        for block in text_blocks:
            if block.kind == "heading" and row > 4:
                row += 1  # une ligne vide avant chaque intertitre
            prefix = "" if block.kind != "bullet" else (f"{block.number}. " if block.number else "• ")
            cell = ws.cell(row=row, column=1, value=("   " * (block.level - 1) if block.kind == "bullet" else "") + prefix + block.text)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.font = Font(bold=block.kind == "heading", size=12 if block.kind == "heading" else 11, name=doc.style.font)
            row += 1
        ws.column_dimensions["A"].width = 100
    wb.properties.title = doc.title
    wb.properties.creator = doc.brand
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
