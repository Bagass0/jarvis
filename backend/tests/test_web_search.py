import httpx
import pytest

from app.services import web_search
from app.services.web_search import PASSAGE_CHARS, _passages, _public_only, search_query


def test_follow_up_question_keeps_the_subject() -> None:
    assert search_query("et à Bordeaux ?", "Prix d'une salle de séminaire à Lyon") == (
        "Prix d'une salle de séminaire à Lyon et à Bordeaux ?"
    )
    long_question = "Quels traiteurs proposent des buffets végétariens pour 200 personnes à Nantes ?"
    assert search_query(long_question, "autre sujet") == long_question


def test_passages_respect_paragraphs_and_size() -> None:
    text = "\n".join(f"Paragraphe {i} " + "mot " * 60 for i in range(20))
    passages = _passages(text)
    assert len(passages) > 1
    assert all(len(p) <= PASSAGE_CHARS * 2 for p in passages)
    assert "Paragraphe 0" in passages[0] and "Paragraphe 19" in passages[-1]


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8000/", "http://localhost/", "http://192.168.1.10/", "http://169.254.169.254/", "http://[::1]/"],
)
async def test_internal_addresses_are_refused(url: str) -> None:
    with pytest.raises(httpx.ConnectError):
        await _public_only(httpx.Request("GET", url))


async def test_search_without_engine_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    class NoEngine:
        searxng_url = None

    monkeypatch.setattr(web_search, "get_settings", lambda: NoEngine())
    assert not web_search.enabled()
    with pytest.raises(web_search.WebSearchError):
        await web_search.search("test")
