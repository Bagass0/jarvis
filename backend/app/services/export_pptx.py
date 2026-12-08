"""PowerPoint à partir de Markdown, avec un modèle maison sobre (16:9) aux couleurs de l'agence.

- diapo de titre : fond de la couleur principale, titre, nom de l'agence et date ;
- chaque titre `#` / `##` ouvre une diapo ; `###` devient un intertitre dans la diapo ;
- paragraphes et puces dans le corps ; tableaux avec en-tête coloré ; un schéma (```dot,
  ```mermaid) a sa diapo, dessiné à la taille de la zone ;
- trop de contenu pour une diapo : la suite part sur une diapo « (suite) » ;
- pied de page : nom de l'agence et numéro de diapo.
Pour utiliser plus tard le vrai modèle .pptx de l'agence, seule cette mise en page changera.
"""

import io
from dataclasses import dataclass, field

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.presentation import Presentation as PresentationType
from pptx.slide import Slide
from pptx.util import Emu, Inches, Pt

from app.services import diagram
from app.services.export import Block, ExportDoc, png_size

WIDTH, HEIGHT = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.7)
BODY_TOP = Inches(1.55)
BODY_HEIGHT = Inches(5.2)
MAX_LINES = 9  # lignes de texte par diapo (une puce longue compte double)
MAX_TABLE_ROWS = 9  # lignes de tableau par diapo, en-tête compris
DARK, GREY, LIGHT = RGBColor(0x11, 0x18, 0x27), RGBColor(0x6B, 0x72, 0x80), RGBColor(0xF3, 0xF4, 0xF6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


@dataclass
class Look:
    """Couleurs et police des diapos (style maison, ou caractéristiques demandées)."""

    accent: RGBColor
    ink: RGBColor  # texte
    background: RGBColor | None  # None = blanc
    stripe: RGBColor  # lignes paires des tableaux
    font: str | None

    @classmethod
    def of(cls, doc: ExportDoc) -> "Look":
        accent = RGBColor.from_string(doc.accent.lstrip("#").upper())
        if doc.style.dark:
            ink = RGBColor.from_string(doc.style.text_color.lstrip("#")) if doc.style.text_color else WHITE
            return cls(accent, ink, DARK, RGBColor(0x1F, 0x29, 0x37), doc.style.font)
        return cls(accent, RGBColor.from_string(doc.ink.lstrip("#")), None, LIGHT, doc.style.font)


@dataclass
class SlidePlan:
    title: str
    lines: list[Block] = field(default_factory=list)
    table: list[list[str]] | None = None
    diagram: Block | None = None


def weight(block: Block) -> int:
    return 1 + len(block.text) // 110


def plan(doc: ExportDoc, items: list[Block]) -> list[SlidePlan]:
    """Répartit les blocs en diapos (pagination comprise)."""
    slides: list[SlidePlan] = []
    current: SlidePlan | None = None

    def new(title: str) -> SlidePlan:
        nonlocal current
        current = SlidePlan(title)
        slides.append(current)
        return current

    for block in items:
        if block.kind == "heading" and block.level <= 2:
            new(block.text)
            continue
        slide = current or new(doc.title)
        if block.kind == "diagram":
            # Un schéma a sa diapo (ou la partage avec un court texte d'introduction)
            if slide.table is not None or slide.diagram is not None or sum(weight(b) for b in slide.lines) > 3:
                slide = new(f"{slide.title.removesuffix(' (suite)')} (suite)")
            slide.diagram = block
            continue
        if block.kind == "table":
            header, body = block.rows[0], block.rows[1:]
            for start in range(0, max(len(body), 1), MAX_TABLE_ROWS - 1):
                # Un tableau a sa diapo (ou partage celle d'un court texte d'introduction)
                if slide.table is not None or slide.diagram is not None or sum(weight(b) for b in slide.lines) > 3:
                    slide = new(f"{slide.title.removesuffix(' (suite)')} (suite)")
                slide.table = [header, *body[start:start + MAX_TABLE_ROWS - 1]]
            continue
        used = sum(weight(b) for b in slide.lines) + (MAX_LINES if slide.table or slide.diagram else 0)
        if used + weight(block) > MAX_LINES and slide.lines:
            slide = new(f"{slide.title.removesuffix(' (suite)')} (suite)")
        slide.lines.append(block)
    return slides


def _bullet(paragraph, char: str | None) -> None:
    props = paragraph._p.get_or_add_pPr()
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in props.findall(qn(tag)):
            props.remove(el)
    if char is None:
        props.append(props.makeelement(qn("a:buNone"), {}))
    else:
        props.set("marL", str(Emu(Inches(0.3 + 0.35 * (paragraph.level)))))
        props.set("indent", str(-Emu(Inches(0.28))))
        props.append(props.makeelement(qn("a:buChar"), {"char": char}))


def _text(slide: Slide, left, top, width, height, text: str, size: int, color: RGBColor, bold=False, align=None,
          font: str | None = None):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    run = frame.paragraphs[0].add_run()
    run.text = text
    run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, color
    if font:
        run.font.name = font
    if align is not None:
        frame.paragraphs[0].alignment = align
    return box


def _title_slide(prs: PresentationType, doc: ExportDoc, look: Look) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = look.accent
    white = WHITE
    box = _text(slide, MARGIN, Inches(2.4), WIDTH - 2 * MARGIN, Inches(2), doc.title, 40, white, bold=True,
                font=look.font)
    box.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    line = slide.shapes.add_shape(1, MARGIN, Inches(4.55), Inches(1.6), Emu(Pt(4)))
    line.fill.solid()
    line.fill.fore_color.rgb = white
    line.line.fill.background()
    _text(slide, MARGIN, Inches(4.8), WIDTH - 2 * MARGIN, Inches(0.8), f"{doc.brand} · {doc.date_label}", 18, white,
          font=look.font)


def _diagram(slide: Slide, block: Block, top, look: Look) -> None:
    """Schéma centré dans la place restante (proportions gardées) ; illisible : son texte."""
    png = diagram.render(block.text, block.lang, "png", accent=f"#{look.accent}", font=look.font)
    box_width, box_height = WIDTH - 2 * MARGIN, HEIGHT - top - Inches(0.8)
    if png is None:
        _text(slide, MARGIN, top, box_width, box_height, block.text, 12, look.ink, font="Consolas")
        return
    px_width, px_height = png_size(png)
    scale = min(box_width / px_width, box_height / px_height, Inches(1) / 200)  # jamais agrandi au-delà de 200 ppp
    width, height = int(px_width * scale), int(px_height * scale)
    slide.shapes.add_picture(io.BytesIO(png), MARGIN + (box_width - width) // 2, top, width, height)


def _content_slide(prs: PresentationType, doc: ExportDoc, page: SlidePlan, number: int, look: Look) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    accent = look.accent
    if look.background is not None:
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = look.background
    _text(slide, MARGIN, Inches(0.45), WIDTH - 2 * MARGIN, Inches(0.8), page.title, 28, look.ink, bold=True,
          font=look.font)
    rule = slide.shapes.add_shape(1, MARGIN, Inches(1.2), Inches(1.2), Emu(Pt(3)))
    rule.fill.solid()
    rule.fill.fore_color.rgb = accent
    rule.line.fill.background()

    top = BODY_TOP
    if page.lines:
        full = page.table is None and page.diagram is None
        height = BODY_HEIGHT if full else Inches(0.45 * sum(weight(b) for b in page.lines) + 0.2)
        frame = slide.shapes.add_textbox(MARGIN, top, WIDTH - 2 * MARGIN, height).text_frame
        frame.word_wrap = True
        for n, block in enumerate(page.lines):
            paragraph = frame.paragraphs[0] if n == 0 else frame.add_paragraph()
            run = paragraph.add_run()
            run.text = block.text
            run.font.size = Pt(16 if block.kind == "heading" else 18 if block.level <= 1 else 16)
            run.font.color.rgb = accent if block.kind == "heading" else look.ink
            run.font.bold = block.kind == "heading"
            if look.font:
                run.font.name = look.font
            paragraph.space_after = Pt(8)
            if block.kind == "bullet":
                paragraph.level = min(block.level - 1, 4)
                _bullet(paragraph, f"{block.number}." if block.number else ("•" if block.level <= 1 else "–"))
            elif block.kind == "code":
                run.font.name, run.font.size = "Consolas", Pt(14)
                _bullet(paragraph, None)
            else:
                _bullet(paragraph, None)
        top += height
    if page.table:
        rows, cols = len(page.table), max(len(r) for r in page.table)
        height = min(Inches(0.42) * rows, HEIGHT - top - Inches(0.8))
        table = slide.shapes.add_table(rows, cols, MARGIN, top, WIDTH - 2 * MARGIN, height).table
        for r, row in enumerate(page.table):
            for c in range(cols):
                cell = table.cell(r, c)
                cell.text = row[c] if c < len(row) else ""
                font = cell.text_frame.paragraphs[0].runs[0].font if cell.text_frame.paragraphs[0].runs else None
                cell.fill.solid()
                cell.fill.fore_color.rgb = accent if r == 0 else (look.stripe if r % 2 == 0 else (look.background or WHITE))
                if font is not None:
                    font.size = Pt(13)
                    font.bold = r == 0
                    font.color.rgb = WHITE if r == 0 else look.ink
                    if look.font:
                        font.name = look.font

    if page.diagram:
        _diagram(slide, page.diagram, top, look)

    footer_top = HEIGHT - Inches(0.55)
    _text(slide, MARGIN, footer_top, Inches(8), Inches(0.4), doc.style.footer or doc.header_text, 11, GREY,
          font=look.font)
    if doc.style.page_numbers:
        _text(slide, WIDTH - MARGIN - Inches(1.5), footer_top, Inches(1.5), Inches(0.4), str(number), 11, GREY,
              align=PP_ALIGN.RIGHT, font=look.font)


def render_pptx(doc: ExportDoc, items: list[Block]) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = WIDTH, HEIGHT
    look = Look.of(doc)
    prs.core_properties.title = doc.title
    prs.core_properties.author = doc.brand
    _title_slide(prs, doc, look)
    for number, page in enumerate(plan(doc, items), start=2):
        _content_slide(prs, doc, page, number, look)
    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()
