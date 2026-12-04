"""Export d'une réponse du chat en PDF ou en Word, aux couleurs de l'agence.

La réponse (Markdown) est analysée une seule fois par markdown-it, puis rendue :
- en PDF : HTML + CSS, mis en page par WeasyPrint (aucune ressource externe n'est chargée) ;
- en Word : document python-docx construit directement à partir des mêmes éléments.
"""

import html
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from docx import Document as WordDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph
from markdown_it import MarkdownIt
from markdown_it.token import Token

ExportFormat = Literal["pdf", "docx"]
MEDIA_TYPES: dict[ExportFormat, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

# HTML brut désactivé : le texte du modèle ne peut pas injecter de balises dans le PDF
MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
MONO = "Consolas"
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
          "octobre", "novembre", "décembre")


def french_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


@dataclass
class ExportDoc:
    title: str
    content: str  # Markdown de la réponse
    brand: str  # nom affiché en en-tête et en pied de page
    color: str  # couleur principale, ex. #2563eb
    day: date
    sources: list[dict[str, Any]] = field(default_factory=list)

    @property
    def date_label(self) -> str:
        return french_date(self.day)

    def markdown(self) -> str:
        """La réponse, suivie de la liste des sources citées."""
        lines = []
        for source in self.sources:
            name = source.get("name") or "Source"
            url = source.get("url")
            label = f"[{name}]({url})" if url else name
            if source.get("location"):  # ex. : feuille « Devis », lignes 2 à 26
                label += f" · {source['location']}"
            lines.append(f"{source.get('n', len(lines) + 1)}. {label}")
        if not lines:
            return self.content
        return f"{self.content.rstrip()}\n\n## Sources\n\n" + "\n".join(lines)


def filename(title: str, fmt: ExportFormat) -> str:
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_title).strip("-")[:60] or "jarvis"
    return f"{slug}.{fmt}"


def render(doc: ExportDoc, fmt: ExportFormat) -> bytes:
    tokens = MARKDOWN.parse(doc.markdown())
    return _pdf(doc, tokens) if fmt == "pdf" else _docx(doc, tokens)


# ---------------------------------------------------------------- PDF


def _pdf_css(doc: ExportDoc) -> str:
    brand = doc.brand.replace("\\", "\\\\").replace('"', '\\"')
    return f"""
@page {{
  size: A4; margin: 2.2cm 2cm 2.2cm; font-family: "Liberation Sans", "DejaVu Sans", sans-serif;
  @top-left {{ content: "{brand}"; color: {doc.color}; font-weight: bold; font-size: 9pt; }}
  @top-right {{ content: "{doc.date_label}"; color: #6b7280; font-size: 9pt; }}
  @bottom-right {{ content: counter(page) " / " counter(pages); color: #6b7280; font-size: 9pt; }}
}}
body {{ font-family: "Liberation Sans", "DejaVu Sans", sans-serif; font-size: 10.5pt;
        line-height: 1.5; color: #111827; }}
h1.title {{ font-size: 20pt; color: {doc.color}; margin: 0 0 18pt;
            padding-bottom: 6pt; border-bottom: 2pt solid {doc.color}; }}
h1, h2, h3, h4 {{ color: #111827; line-height: 1.25; margin: 16pt 0 6pt; page-break-after: avoid; }}
h1 {{ font-size: 16pt; }} h2 {{ font-size: 13.5pt; color: {doc.color}; }} h3 {{ font-size: 12pt; }}
p {{ margin: 0 0 7pt; }}
ul, ol {{ margin: 0 0 7pt; padding-left: 18pt; }}
li {{ margin: 2pt 0; }}
a {{ color: {doc.color}; text-decoration: none; }}
code {{ font-family: "Liberation Mono", "DejaVu Sans Mono", monospace; font-size: 9pt;
        background: #f3f4f6; padding: 1pt 3pt; border-radius: 3pt; }}
pre {{ background: #f3f4f6; padding: 8pt 10pt; border-radius: 4pt; white-space: pre-wrap; }}
pre code {{ background: none; padding: 0; }}
blockquote {{ margin: 0 0 7pt; padding: 2pt 10pt; border-left: 3pt solid {doc.color}; color: #374151; }}
table {{ border-collapse: collapse; width: 100%; margin: 4pt 0 10pt; font-size: 9.5pt; }}
th, td {{ border: 0.75pt solid #d1d5db; padding: 4pt 6pt; text-align: left; vertical-align: top; }}
th {{ background: {doc.color}; color: white; }}
tr:nth-child(even) td {{ background: #f9fafb; }}
hr {{ border: none; border-top: 0.75pt solid #d1d5db; margin: 12pt 0; }}
"""


def _pdf(doc: ExportDoc, tokens: list[Token]) -> bytes:
    from weasyprint import HTML, URLFetcher  # import tardif : la bibliothèque est lourde à charger

    body = MARKDOWN.renderer.render(tokens, MARKDOWN.options, {})
    page = (
        f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><style>{_pdf_css(doc)}</style></head>'
        f'<body><h1 class="title">{html.escape(doc.title)}</h1>{body}</body></html>'
    )
    # Aucun protocole autorisé : les images du Markdown ne sont pas chargées, rien ne sort de la machine
    return HTML(string=page, url_fetcher=URLFetcher(allowed_protocols=())).write_pdf()


# ---------------------------------------------------------------- Word


def _rgb(color: str) -> RGBColor:
    return RGBColor.from_string(color.lstrip("#").upper())


def _field(paragraph: Paragraph, instruction: str) -> None:
    """Champ Word calculé à l'ouverture (ex. numéro de page)."""
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), instruction)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    fld.append(run)
    paragraph._p.append(fld)


def _hyperlink(paragraph: Paragraph, url: str, text: str, color: str) -> None:
    rel = paragraph.part.relate_to(
        url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True
    )
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    for tag, val in (("w:color", color.lstrip("#")), ("w:u", "single")):
        el = OxmlElement(tag)
        el.set(qn("w:val"), val)
        props.append(el)
    run.append(props)
    t = OxmlElement("w:t")
    t.text = text
    t.set(qn("xml:space"), "preserve")
    run.append(t)
    link.append(run)
    paragraph._p.append(link)


def _shade(element: Any, fill: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), fill.lstrip("#"))
    element.append(shd)


def _inline(paragraph: Paragraph, children: list[Token], color: str, bold: bool = False) -> None:
    italic = strike = False
    link: str | None = None
    link_text: list[str] = []
    for t in children:
        match t.type:
            case "strong_open" | "strong_close":
                bold = t.type == "strong_open"
            case "em_open" | "em_close":
                italic = t.type == "em_open"
            case "s_open" | "s_close":
                strike = t.type == "s_open"
            case "link_open":
                link, link_text = str(t.attrGet("href") or ""), []
            case "link_close":
                if link and link.startswith(("http://", "https://", "mailto:")):
                    _hyperlink(paragraph, link, "".join(link_text) or link, color)
                else:
                    paragraph.add_run("".join(link_text))
                link = None
            case "softbreak":
                paragraph.add_run(" ")
            case "hardbreak":
                paragraph.add_run().add_break()
            case "text" | "code_inline" | "image":
                text = t.content if t.type != "image" else (t.content or "")
                if link is not None:
                    link_text.append(text)
                    continue
                run = paragraph.add_run(text)
                run.bold, run.italic, run.font.strike = bold, italic, strike
                if t.type == "code_inline":
                    run.font.name = MONO
                    run.font.size = Pt(9.5)


def _docx(doc: ExportDoc, tokens: list[Token]) -> bytes:
    word = WordDocument()
    normal = word.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    for name in ("Title", "Heading 1", "Heading 2", "Heading 3", "Heading 4"):
        word.styles[name].font.color.rgb = _rgb(doc.color)

    section = word.sections[0]
    head = section.header.paragraphs[0]
    brand = head.add_run(doc.brand)
    brand.bold, brand.font.color.rgb = True, _rgb(doc.color)
    head.add_run(f"\t\t{doc.date_label}").font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    foot = section.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _field(foot, "PAGE")
    foot.add_run(" / ")
    _field(foot, "NUMPAGES")

    word.add_heading(doc.title, level=0)

    lists: list[list[Any]] = []  # pile de [ordonnée ?, numéro courant]
    new_item = False  # le prochain paragraphe ouvre un élément de liste
    quote = 0
    paragraph: Paragraph | None = None
    i = 0
    while i < len(tokens):
        t = tokens[i]
        match t.type:
            case "heading_open":
                paragraph = word.add_heading(level=min(int(t.tag[1]), 4))
            case "paragraph_open":
                paragraph = word.add_paragraph()
                if lists:
                    ordered, number = lists[-1]
                    depth = len(lists)
                    if not ordered and new_item:
                        paragraph.style = word.styles["List Bullet" + ("" if depth == 1 else f" {min(depth, 3)}")]
                    else:
                        paragraph.paragraph_format.left_indent = Pt(18 * depth)
                        if new_item:  # numéro écrit en clair : pas de suite d'une liste à l'autre
                            paragraph.paragraph_format.first_line_indent = Pt(-14)
                            paragraph.add_run(f"{number}. ")
                    new_item = False
                elif quote:
                    paragraph.style = word.styles["Quote"]
            case "inline" if paragraph is not None:
                _inline(paragraph, t.children or [], doc.color)
            case "bullet_list_open" | "ordered_list_open":
                lists.append([t.type == "ordered_list_open", int(t.attrGet("start") or 1) - 1])
            case "bullet_list_close" | "ordered_list_close":
                lists.pop()
            case "list_item_open":
                lists[-1][1] += 1
                new_item = True
            case "blockquote_open" | "blockquote_close":
                quote += 1 if t.type == "blockquote_open" else -1
            case "fence" | "code_block":
                code = word.add_paragraph()
                _shade(code._p.get_or_add_pPr(), "#F3F4F6")
                for n, line in enumerate(t.content.rstrip("\n").split("\n")):
                    if n:
                        code.add_run().add_break()
                    run = code.add_run(line)
                    run.font.name, run.font.size = MONO, Pt(9)
            case "hr":
                word.add_paragraph()
            case "table_open":
                i = _table(word, tokens, i, doc.color)
        i += 1

    buffer = io.BytesIO()
    word.save(buffer)
    return buffer.getvalue()


def _table(word: Any, tokens: list[Token], start: int, color: str) -> int:
    """Construit le tableau qui commence à tokens[start] ; renvoie l'indice de sa fin."""
    rows: list[list[Token]] = []
    i = start
    while tokens[i].type != "table_close":
        if tokens[i].type == "tr_open":
            rows.append([])
        elif tokens[i].type == "inline":
            rows[-1].append(tokens[i])
        i += 1
    cols = max((len(r) for r in rows), default=0)
    if not cols:
        return i
    table = word.add_table(rows=len(rows), cols=cols)
    table.style = word.styles["Table Grid"]
    for r, row in enumerate(rows):
        for c, cell_token in enumerate(row):
            cell = table.cell(r, c)
            _inline(cell.paragraphs[0], cell_token.children or [], color, bold=r == 0)
            if r == 0:
                _shade(cell._tc.get_or_add_tcPr(), color)
                for run in cell.paragraphs[0].runs:
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    word.add_paragraph()
    return i
