"""Fabrication de fichiers : fiche de style, Excel, PowerPoint et outil create_file."""

import io
from dataclasses import replace

import pytest
from docx import Document as WordDocument
from docx.enum.section import WD_ORIENT
from openpyxl import load_workbook
from pptx import Presentation

from app.services import export, file_tool
from app.services.export_xlsx import to_number
from tests.test_export import make_doc


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12 000 €", 12000),
        ("8 500,50 €", 8500.5),
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("15 %", 0.15),
        ("3 k€", 3000),
        ("-42", -42),
        ("Lieu", None),
        ("2027-01-15", None),
    ],
)
def test_to_number(text, expected):
    result = to_number(text)
    assert (result[0] if result else None) == expected


def test_style_reads_names_and_ignores_unsafe_values():
    style = export.FileStyle.model_validate(
        {"color": "bordeaux", "text_color": "#abc", "font": "Arial; } body {", "unknown": 1}
    )
    assert style.color == "#7F1D1D"
    assert style.text_color == "#AABBCC"
    assert style.font is None


def test_xlsx_tables_become_sheets_with_numbers_and_totals():
    doc = replace(make_doc(), content="## Budget\n\n| Poste | Montant |\n|---|---|\n| Lieu | 12 000 € |\n"
                  "| Traiteur | 8 500 € |\n| Total | 20 500 € |\n\nÀ valider.")
    wb = load_workbook(io.BytesIO(export.render(doc, "xlsx")))
    assert wb.sheetnames == ["Budget", "Notes"]
    sheet = wb["Budget"]
    assert sheet["B2"].value == 12000
    assert sheet["B4"].value == "=SUM(B2:B3)"


def test_pptx_has_title_slide_and_one_slide_per_section():
    prs = Presentation(io.BytesIO(export.render(make_doc(), "pptx")))
    texts = [" ".join(s.text_frame.text for s in slide.shapes if s.has_text_frame) for slide in prs.slides]
    assert "Séminaire Thiga 2027" in texts[0]
    assert any("Proposition pour le séminaire" in t for t in texts[1:])


def test_docx_follows_requested_style():
    style = export.FileStyle(font="Times New Roman", landscape=True, footer="Confidentiel", cover_page=True)
    data = export.render(replace(make_doc(), style=style), "docx")
    word = WordDocument(io.BytesIO(data))
    assert word.sections[0].orientation == WD_ORIENT.LANDSCAPE
    assert word.styles["Normal"].font.name == "Times New Roman"
    assert "Confidentiel" in word.sections[0].footer.paragraphs[0].text


def test_pdf_with_style():
    style = export.FileStyle(color="vert", landscape=True, cover_page=True, footer="Confidentiel")
    assert export.render(replace(make_doc(), style=style), "pdf").startswith(b"%PDF")


def test_tool_parses_call_and_reports_errors():
    spec = file_tool.parse({"format": "Excel", "title": "Budget", "content": "| a |\n|---|\n| 1 |",
                            "style": {"color": "vert"}})
    assert isinstance(spec, file_tool.FileSpec)
    assert spec.format == "xlsx" and spec.style.color == "#16A34A"
    error = file_tool.parse({"format": "odt", "title": "", "content": "x"})
    assert isinstance(error, str) and "create_file" in error


def test_tool_schema_has_no_null_types():
    style = file_tool.FILE_TOOL["function"]["parameters"]["properties"]["style"]["properties"]
    assert style["font_size"]["type"] == "number"
    assert style["landscape"]["type"] == "boolean"
    assert all("anyOf" not in p for p in style.values())


@pytest.mark.parametrize(
    ("question", "offered"),
    [
        ("Fais-moi un Excel du budget", True),
        ("Tu peux me mettre ça dans un fichier Word ?", True),
        ("Prépare une présentation de 5 diapos", True),
        ("Exporte-moi ça en PDF", True),
        ("Donne trois idées d'animation pour un séminaire", False),
        ("Fais-moi un tableau comparatif des traiteurs", False),
        ("Rédige un mail de relance au client", False),
    ],
)
def test_tool_offered_only_when_a_file_is_asked(question, offered):
    assert file_tool.asked(question) is offered


def test_tool_offered_to_retouch_previous_file():
    assert file_tool.asked("Mets les titres en rouge", previous_answer_made_file=True)


def test_parse_title_without_extension():
    spec = file_tool.parse({"format": "xlsx", "title": "Suivi_Budget.xlsx", "content": "x"})
    assert spec.title == "Suivi Budget"
