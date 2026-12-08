"""Fichiers PDF, Word, Excel et PowerPoint aux couleurs de l'agence, à partir de Markdown.

Sert aux fichiers que le modèle fabrique à la demande (outil `create_file`). Le Markdown est analysé une seule fois par markdown-it, puis rendu :
- en PDF : HTML + CSS, mis en page par WeasyPrint (aucune ressource externe n'est chargée) ;
- en Word : document python-docx construit directement à partir des mêmes éléments ;
- en Excel et PowerPoint : à partir d'une version simplifiée (`blocks`) : titres, paragraphes,
  puces, tableaux, schémas (voir export_xlsx.py et export_pptx.py).
Les blocs ```dot / ```mermaid sont dessinés en schémas (voir diagram.py).
"""

import html
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from docx import Document as WordDocument
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Pt, RGBColor
from docx.text.paragraph import Paragraph
from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.services import diagram

ExportFormat = Literal["pdf", "docx", "xlsx", "pptx"]
MEDIA_TYPES: dict[ExportFormat, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

# HTML brut désactivé : le texte du modèle ne peut pas injecter de balises dans le PDF
MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
MONO = "Consolas"
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
          "octobre", "novembre", "décembre")


def french_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


# Couleurs que l'utilisateur peut nommer (« titres en bordeaux »)
COLOR_NAMES = {
    "noir": "#111827", "blanc": "#FFFFFF", "gris": "#6B7280", "rouge": "#DC2626", "bordeaux": "#7F1D1D",
    "orange": "#EA580C", "jaune": "#CA8A04", "or": "#B8860B", "doré": "#B8860B", "vert": "#16A34A",
    "vert foncé": "#14532D", "turquoise": "#0D9488", "bleu": "#2563EB", "bleu ciel": "#0EA5E9",
    "bleu marine": "#1E3A8A", "marine": "#1E3A8A", "violet": "#7C3AED", "rose": "#DB2777", "marron": "#78350F",
}
SAFE_FONT = re.compile(r"^[\w \-]{1,60}$")


def to_hex(value: str | None) -> str | None:
    """« #c00 », « cc0000 », « bordeaux » -> « #CC0000 » ; None si illisible."""
    if not value:
        return None
    text = value.strip().lower()
    if text in COLOR_NAMES:
        return COLOR_NAMES[text]
    text = text.lstrip("#")
    if re.fullmatch(r"[0-9a-f]{3}", text):
        text = "".join(c * 2 for c in text)
    return f"#{text.upper()}" if re.fullmatch(r"[0-9a-f]{6}", text) else None


class FileStyle(BaseModel):
    """Caractéristiques demandées par l'utilisateur ; tout est facultatif (sinon : style maison)."""

    model_config = ConfigDict(extra="ignore")

    font: str | None = Field(None, description="Police, ex. Arial, Times New Roman, Calibri, Roboto")
    font_size: float | None = Field(None, ge=6, le=40, description="Taille du texte en points")
    color: str | None = Field(None, description="Couleur principale (titres, tableaux) : #RRGGBB ou nom")
    text_color: str | None = Field(None, description="Couleur du texte : #RRGGBB ou nom")
    landscape: bool = Field(False, description="Page à l'italienne (PDF, Word)")
    cover_page: bool = Field(False, description="Page de garde (PDF, Word)")
    header: str | None = Field(None, max_length=120, description="Texte en haut des pages")
    footer: str | None = Field(None, max_length=120, description="Texte en bas des pages")
    page_numbers: bool = Field(True, description="Numéros de page")
    line_spacing: float | None = Field(None, ge=1, le=3, description="Interligne, ex. 1.5")
    dark: bool = Field(False, description="Diapositives sur fond sombre (PowerPoint)")

    @field_validator("color", "text_color", mode="before")
    @classmethod
    def _color(cls, value: Any) -> str | None:
        return to_hex(value) if isinstance(value, str) else None

    @field_validator("font", mode="before")
    @classmethod
    def _font(cls, value: Any) -> str | None:
        return value.strip() if isinstance(value, str) and SAFE_FONT.match(value.strip()) else None


@dataclass
class ExportDoc:
    title: str
    content: str  # Markdown de la réponse
    brand: str  # nom affiché en en-tête et en pied de page
    color: str  # couleur principale de l'agence, ex. #2563eb
    day: date
    sources: list[dict[str, Any]] = field(default_factory=list)
    style: FileStyle = field(default_factory=FileStyle)

    @property
    def date_label(self) -> str:
        return french_date(self.day)

    @property
    def accent(self) -> str:
        return self.style.color or self.color

    @property
    def ink(self) -> str:
        return self.style.text_color or "#111827"

    @property
    def header_text(self) -> str:
        return self.style.header if self.style.header is not None else self.brand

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
    if fmt == "xlsx":
        from app.services.export_xlsx import render_xlsx

        return render_xlsx(doc, blocks(tokens))
    if fmt == "pptx":
        from app.services.export_pptx import render_pptx

        return render_pptx(doc, blocks(tokens))
    return _pdf(doc, tokens) if fmt == "pdf" else _docx(doc, tokens)


# ---------------------------------------------------------------- version simplifiée


@dataclass
class Block:
    """Un élément du document : heading (level), paragraph, bullet (level, number), table, code,
    diagram (text = source, lang = dot ou mermaid)."""

    kind: Literal["heading", "paragraph", "bullet", "table", "code", "diagram"]
    text: str = ""
    level: int = 1  # titre : 1 à 6 ; puce : profondeur
    number: int | None = None  # puce numérotée
    rows: list[list[str]] = field(default_factory=list)  # tableau, 1re ligne = en-têtes
    lang: str = ""  # schéma : dot ou mermaid


def plain(children: list[Token]) -> str:
    """Texte d'une ligne Markdown, sans la mise en forme."""
    out = []
    for t in children:
        if t.type in ("text", "code_inline"):
            out.append(t.content)
        elif t.type == "softbreak":
            out.append(" ")
        elif t.type == "hardbreak":
            out.append("\n")
        elif t.type == "image":
            out.append(t.content or "")
    return "".join(out).strip()


def blocks(tokens: list[Token]) -> list[Block]:
    out: list[Block] = []
    lists: list[list[Any]] = []  # pile de [ordonnée ?, numéro courant]
    new_item = False
    pending: Block | None = None  # bloc qui attend son texte (jeton `inline` suivant)
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.type == "heading_open":
            pending = Block("heading", level=int(t.tag[1]))
        elif t.type == "paragraph_open":
            if lists and new_item:
                ordered, number = lists[-1]
                pending = Block("bullet", level=len(lists), number=number if ordered else None)
            else:
                pending = Block("paragraph")
            new_item = False
        elif t.type == "inline" and pending is not None:
            pending.text = plain(t.children or [])
            out.append(pending)
            pending = None
        elif t.type in ("bullet_list_open", "ordered_list_open"):
            lists.append([t.type == "ordered_list_open", int(t.attrGet("start") or 1) - 1])
        elif t.type in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif t.type == "list_item_open":
            lists[-1][1] += 1
            new_item = True
        elif t.type == "fence" and (lang := diagram.language(t.info)):
            out.append(Block("diagram", text=t.content, lang=lang))
        elif t.type in ("fence", "code_block"):
            out.append(Block("code", text=t.content.rstrip("\n")))
        elif t.type == "table_open":
            rows: list[list[str]] = []
            while tokens[i].type != "table_close":
                if tokens[i].type == "tr_open":
                    rows.append([])
                elif tokens[i].type == "inline":
                    rows[-1].append(plain(tokens[i].children or []))
                i += 1
            if rows:
                out.append(Block("table", rows=rows))
        i += 1
    return out


# ---------------------------------------------------------------- PDF


def _css_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _pdf_css(doc: ExportDoc) -> str:
    style = doc.style
    fonts = f'"{style.font}", ' if style.font else ""
    family = f'{fonts}"Liberation Sans", "DejaVu Sans", sans-serif'
    size = style.font_size or 10.5
    footer = f'@bottom-left {{ content: "{_css_text(style.footer)}"; color: #6b7280; font-size: 9pt; }}' if style.footer else ""
    numbers = '@bottom-right { content: counter(page) " / " counter(pages); color: #6b7280; font-size: 9pt; }'
    return f"""
@page {{
  size: A4 {"landscape" if style.landscape else "portrait"}; margin: 2.2cm 2cm 2.2cm; font-family: {family};
  @top-left {{ content: "{_css_text(doc.header_text)}"; color: {doc.accent}; font-weight: bold; font-size: 9pt; }}
  @top-right {{ content: "{doc.date_label}"; color: #6b7280; font-size: 9pt; }}
  {footer}
  {numbers if style.page_numbers else ""}
}}
@page cover {{ @top-left {{ content: none; }} @top-right {{ content: none; }} @bottom-right {{ content: none; }} }}
section.cover {{ page: cover; page-break-after: always; height: 22cm; display: flex; flex-direction: column;
                justify-content: center; }}
section.cover h1 {{ font-size: 32pt; color: {doc.accent}; border: none; margin: 0 0 12pt; }}
section.cover p {{ font-size: 13pt; color: #6b7280; border-top: 3pt solid {doc.accent}; padding-top: 10pt; }}
body {{ font-family: {family}; font-size: {size}pt;
        line-height: {style.line_spacing or 1.5}; color: {doc.ink}; }}
h1.title {{ font-size: {size * 1.9:.1f}pt; color: {doc.accent}; margin: 0 0 18pt;
            padding-bottom: 6pt; border-bottom: 2pt solid {doc.accent}; }}
h1, h2, h3, h4 {{ color: {doc.ink}; line-height: 1.25; margin: 16pt 0 6pt; page-break-after: avoid; }}
h1 {{ font-size: {size * 1.5:.1f}pt; }} h2 {{ font-size: {size * 1.3:.1f}pt; color: {doc.accent}; }}
h3 {{ font-size: {size * 1.15:.1f}pt; }}
p {{ margin: 0 0 7pt; }}
ul, ol {{ margin: 0 0 7pt; padding-left: 18pt; }}
li {{ margin: 2pt 0; }}
a {{ color: {doc.accent}; text-decoration: none; }}
code {{ font-family: "Liberation Mono", "DejaVu Sans Mono", monospace; font-size: 9pt;
        background: #f3f4f6; padding: 1pt 3pt; border-radius: 3pt; }}
pre {{ background: #f3f4f6; padding: 8pt 10pt; border-radius: 4pt; white-space: pre-wrap; }}
pre code {{ background: none; padding: 0; }}
figure.diagram {{ margin: 8pt 0 12pt; text-align: center; page-break-inside: avoid; }}
figure.diagram svg {{ max-width: 100%; height: auto; }}
blockquote {{ margin: 0 0 7pt; padding: 2pt 10pt; border-left: 3pt solid {doc.accent}; color: #374151; }}
table {{ border-collapse: collapse; width: 100%; margin: 4pt 0 10pt; font-size: 9.5pt; }}
th, td {{ border: 0.75pt solid #d1d5db; padding: 4pt 6pt; text-align: left; vertical-align: top; }}
th {{ background: {doc.accent}; color: white; }}
tr:nth-child(even) td {{ background: #f9fafb; }}
hr {{ border: none; border-top: 0.75pt solid #d1d5db; margin: 12pt 0; }}
"""


def _cover(doc: ExportDoc) -> str:
    if not doc.style.cover_page:
        return ""
    return (
        f'<section class="cover"><h1>{html.escape(doc.title)}</h1>'
        f"<p>{html.escape(doc.brand)} · {doc.date_label}</p></section>"
    )


def _pdf_fence(self: Any, tokens: list[Token], idx: int, options: Any, env: dict[str, Any]) -> str:
    """Bloc de code ; les schémas (```dot, ```mermaid) sont dessinés en SVG."""
    token, doc = tokens[idx], env.get("doc")
    lang = diagram.language(token.info)
    if lang and doc is not None:
        svg = diagram.render(token.content, lang, "svg", accent=doc.accent, font=doc.style.font)
        if svg:
            return f'<figure class="diagram">{svg.decode()}</figure>\n'
    return self.fence(tokens, idx, options, env)


MARKDOWN.add_render_rule("fence", _pdf_fence)


def _pdf(doc: ExportDoc, tokens: list[Token]) -> bytes:
    from weasyprint import HTML, URLFetcher  # import tardif : la bibliothèque est lourde à charger

    body = MARKDOWN.renderer.render(tokens, MARKDOWN.options, {"doc": doc})
    page = (
        f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><style>{_pdf_css(doc)}</style></head>'
        f"<body>{_cover(doc)}<h1 class=\"title\">{html.escape(doc.title)}</h1>{body}</body></html>"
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


def png_size(png: bytes) -> tuple[int, int]:
    """Largeur et hauteur d'une image PNG, en pixels (lues dans son en-tête)."""
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def _picture(word: Any, png: bytes) -> None:
    """Schéma centré, à sa taille (200 ppp), réduit à la largeur de la page si besoin."""
    section = word.sections[-1]
    usable = section.page_width - section.left_margin - section.right_margin
    width = min(Emu(int(png_size(png)[0] / 200 * 914400)), usable)
    word.add_picture(io.BytesIO(png), width=width)
    word.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER


def _docx(doc: ExportDoc, tokens: list[Token]) -> bytes:
    style = doc.style
    word = WordDocument()
    normal = word.styles["Normal"]
    normal.font.name, normal.font.size = style.font or "Calibri", Pt(style.font_size or 11)
    normal.font.color.rgb = _rgb(doc.ink)
    if style.line_spacing:
        normal.paragraph_format.line_spacing = style.line_spacing
    for name in ("Title", "Heading 1", "Heading 2", "Heading 3", "Heading 4"):
        word.styles[name].font.color.rgb = _rgb(doc.accent)
        if style.font:
            word.styles[name].font.name = style.font

    section = word.sections[0]
    if style.landscape:
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width, section.page_height = section.page_height, section.page_width
    head = section.header.paragraphs[0]
    brand = head.add_run(doc.header_text)
    brand.bold, brand.font.color.rgb = True, _rgb(doc.accent)
    head.add_run(f"\t\t{doc.date_label}").font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    foot = section.footer.paragraphs[0]
    if style.footer:
        foot.add_run(style.footer + ("\t\t" if style.page_numbers else "")).font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    else:
        foot.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if style.page_numbers:
        _field(foot, "PAGE")
        foot.add_run(" / ")
        _field(foot, "NUMPAGES")

    if style.cover_page:  # page de garde : titre, agence et date, puis saut de page
        section.different_first_page_header_footer = True
        for _ in range(8):
            word.add_paragraph()
        cover = word.add_paragraph()
        run = cover.add_run(doc.title)
        run.bold, run.font.size, run.font.color.rgb = True, Pt(32), _rgb(doc.accent)
        meta = word.add_paragraph().add_run(f"{doc.brand} · {doc.date_label}")
        meta.font.size, meta.font.color.rgb = Pt(14), RGBColor(0x6B, 0x72, 0x80)
        meta.add_break(WD_BREAK.PAGE)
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
                _inline(paragraph, t.children or [], doc.accent)
            case "bullet_list_open" | "ordered_list_open":
                lists.append([t.type == "ordered_list_open", int(t.attrGet("start") or 1) - 1])
            case "bullet_list_close" | "ordered_list_close":
                lists.pop()
            case "list_item_open":
                lists[-1][1] += 1
                new_item = True
            case "blockquote_open" | "blockquote_close":
                quote += 1 if t.type == "blockquote_open" else -1
            case "fence" if (lang := diagram.language(t.info)) and (
                png := diagram.render(t.content, lang, "png", accent=doc.accent, font=style.font)
            ):
                _picture(word, png)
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
                i = _table(word, tokens, i, doc.accent)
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
