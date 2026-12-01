from pathlib import Path

import docx
from openpyxl import Workbook

from app.services.chunking import MAX_CHARS, chunk_context, chunk_section, chunk_sections
from app.services.extraction import Section, extract, rows_to_sections, unsupported_reason
from app.services.knowledge import clean_relative_path, is_skipped, query_text_for


def test_rows_keep_their_headers() -> None:
    rows = [
        ["Fournisseur", "Ville", "Prix"],
        ["Saveurs & Co", "Lyon", "48"],
        ["", "", ""],  # ligne vide ignorée
        ["Le Comptoir", "", "39"],  # cellule vide ignorée
    ]
    sections = rows_to_sections(rows, "feuille « Traiteurs »")
    assert len(sections) == 1
    assert sections[0].location == "feuille « Traiteurs », lignes 2 à 3"
    assert sections[0].text.splitlines() == [
        "Fournisseur : Saveurs & Co · Ville : Lyon · Prix : 48",
        "Fournisseur : Le Comptoir · Prix : 39",
    ]


def test_chunks_respect_size_and_overlap() -> None:
    paragraphs = [f"Paragraphe {i} : " + "texte " * 60 for i in range(20)]
    chunks = chunk_section(Section("page 1", "\n\n".join(paragraphs)))
    assert len(chunks) > 3
    assert all(len(c.content) <= MAX_CHARS for c in chunks)
    assert all(c.location == "page 1" for c in chunks)
    # Chevauchement : la fin d'un passage ouvre le suivant (même avec de longs paragraphes)
    for previous, following in zip(chunks, chunks[1:], strict=False):
        overlap = following.content.splitlines()[0]
        assert 0 < len(overlap) <= 200 and previous.content.endswith(overlap)


def test_very_long_paragraph_is_split() -> None:
    chunks = chunk_sections([Section("", "mot " * 2000)])
    assert len(chunks) > 1 and all(len(c.content) <= MAX_CHARS for c in chunks)


def test_chunk_context_uses_the_folder_path() -> None:
    assert (
        chunk_context("2025/Salon X/Devis/traiteur.pdf", "page 3")
        == "Dossier : 2025 › Salon X › Devis · Fichier : traiteur.pdf · page 3"
    )
    assert chunk_context("devis.pdf", "") == "Fichier : devis.pdf"


def test_relative_paths_are_sanitized() -> None:
    assert clean_relative_path("../../etc/passwd", "passwd") == "etc/passwd"
    assert clean_relative_path("\\\\NAS\\Clients\\devis.pdf", "devis.pdf") == "NAS/Clients/devis.pdf"
    assert clean_relative_path(None, "devis.pdf") == "devis.pdf"
    assert is_skipped(".DS_Store") and is_skipped("~$devis.docx") and not is_skipped("devis.docx")


def test_supported_formats() -> None:
    assert unsupported_reason(".pdf") is None and unsupported_reason(".xlsx") is None
    assert "docx" in (unsupported_reason(".doc") or "")
    assert unsupported_reason(".jpg") is not None


def test_extract_docx_and_xlsx(tmp_path: Path) -> None:
    document = docx.Document()
    document.add_heading("Budget", 1)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Traiteur", "12 000 €"
    document.save(tmp_path / "p.docx")
    text = extract(tmp_path / "p.docx", ".docx").text
    assert "## Budget" in text and "Traiteur | 12 000 €" in text

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Hôtels"
    sheet.append(["Hôtel", "Ville", "Prix"])
    sheet.append(["Mercure", "Bordeaux", 135.0])
    workbook.save(tmp_path / "h.xlsx")
    extracted = extract(tmp_path / "h.xlsx", ".xlsx")
    assert extracted.sections[0].location == "feuille « Hôtels », lignes 2 à 2"
    assert extracted.sections[0].text == "Hôtel : Mercure · Ville : Bordeaux · Prix : 135"


def test_query_instruction_only_for_qwen3_embedding() -> None:
    assert query_text_for("qwen3-embedding:0.6b", "hôtel").endswith("Query: hôtel")
    assert query_text_for("bge-m3:latest", "hôtel") == "hôtel"
