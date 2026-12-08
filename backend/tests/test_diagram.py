"""Schémas des fichiers fabriqués : Mermaid -> Graphviz, refus des attributs dangereux, rendu."""

import io
import shutil
from dataclasses import replace

import pytest
from docx import Document as WordDocument

from app.services import diagram, export
from tests.test_export import make_doc

needs_dot = pytest.mark.skipif(shutil.which("dot") is None, reason="Graphviz absent")


def test_language_of_code_blocks():
    assert diagram.language("dot") == "dot"
    assert diagram.language("Graphviz") == "dot"
    assert diagram.language("mermaid") == "mermaid"
    assert diagram.language("python") is None
    assert diagram.language("") is None


def test_mermaid_flowchart_becomes_graphviz():
    dot = diagram.mermaid_to_dot(
        'flowchart LR\n  A[Question] --> B{"Pertinent ?"}\n  B -->|oui| C[(Index)]\n  B -- non --> D(Ignoré)\n'
        "  subgraph S [Recherche]\n  C\n  end\n  D -.-> A"
    )
    assert "rankdir=LR" in dot
    assert '"B" [label="Pertinent ?", shape=diamond]' in dot
    assert '"C" [label="Index", shape=cylinder]' in dot
    assert '"B" -> "C" [label="oui"]' in dot
    assert '"B" -> "D" [label="non"]' in dot
    assert '"D" -> "A" [style=dashed]' in dot
    assert 'label="Recherche"' in dot


def test_other_mermaid_diagrams_are_not_converted():
    assert diagram.mermaid_to_dot("sequenceDiagram\n  A->>B: bonjour") is None


def test_attributes_reading_server_files_are_refused():
    for source in ('digraph { a [image="/etc/hosts"]; }', 'digraph { a [shapefile="/x"]; }', "digraph { imagepath=\"/\" }"):
        assert diagram.render(source, "dot", "png", accent="#2563EB") is None


@needs_dot
def test_diagram_is_drawn_in_pdf_and_word():
    doc = replace(make_doc(), content="## Schéma\n\n```dot\ndigraph { Question -> Recherche -> Réponse; }\n```\n")
    svg = diagram.render("digraph { a -> b; }", "dot", "svg", accent="#2563EB")
    assert svg.startswith(b"<svg")
    assert export.render(doc, "pdf").startswith(b"%PDF")
    word = WordDocument(io.BytesIO(export.render(doc, "docx")))
    assert len(word.inline_shapes) == 1


def test_unreadable_diagram_stays_as_code():
    doc = replace(make_doc(), content="```dot\nceci n'est pas un graphe {{{\n```\n")
    word = WordDocument(io.BytesIO(export.render(doc, "docx")))
    assert len(word.inline_shapes) == 0
    assert any("ceci n'est pas un graphe" in p.text for p in word.paragraphs)
