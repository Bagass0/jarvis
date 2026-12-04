import io
from datetime import date

import pytest
from docx import Document as WordDocument

from app.services import export

SAMPLE = """## Proposition pour le séminaire

Voici une **proposition** pour *Thiga* [1], avec un ~~ancien~~ nouveau budget.

1. Accueil des participants
2. Plénière
   - micro HF
   - écran LED

| Poste | Montant HT |
|---|---|
| Lieu | 12 000 € |
| Traiteur | 8 500 € |

> Prévoir une option de repli en cas de pluie.

```
total = 20500
```

<img src="http://169.254.169.254/x"> ![photo](http://127.0.0.1/photo.png) [site](https://example.com)
"""


def make_doc() -> export.ExportDoc:
    return export.ExportDoc(
        title="Séminaire Thiga 2027",
        content=SAMPLE,
        brand="Agence",
        color="#2563eb",
        day=date(2026, 12, 3),
        sources=[{"n": 1, "name": "devis_thiga.xlsx", "location": "lignes 2 à 9"}, {"n": 2, "kind": "web", "name": "Lieu", "url": "https://a.fr"}],
    )


def test_markdown_lists_sources() -> None:
    text = make_doc().markdown()
    assert text.endswith("## Sources\n\n1. devis_thiga.xlsx · lignes 2 à 9\n2. [Lieu](https://a.fr)")


def test_filename_is_ascii() -> None:
    assert export.filename("Séminaire Thiga : 2027 !", "pdf") == "Seminaire-Thiga-2027.pdf"
    assert export.filename("???", "docx") == "jarvis.docx"


def test_docx_keeps_structure() -> None:
    word = WordDocument(io.BytesIO(export.render(make_doc(), "docx")))
    texts = [p.text for p in word.paragraphs]
    assert texts[0] == "Séminaire Thiga 2027"
    assert "Proposition pour le séminaire" in texts
    assert "1. Accueil des participants" in texts and "2. Plénière" in texts
    assert any(p.style.name == "List Bullet 2" and p.text == "micro HF" for p in word.paragraphs)
    assert [c.text for c in word.tables[0].rows[1].cells] == ["Lieu", "12 000 €"]
    assert "total = 20500" in texts
    assert "<img" in "".join(texts)  # le HTML du modèle reste du texte
    assert "3 décembre 2026" in word.sections[0].header.paragraphs[0].text


def test_pdf_is_rendered_without_fetching() -> None:
    pytest.importorskip("weasyprint")
    data = export.render(make_doc(), "pdf")
    assert data.startswith(b"%PDF")
