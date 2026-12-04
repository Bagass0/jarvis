from types import SimpleNamespace

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.llm.registry import normalize_tag
from app.services.catalog import load_catalog
from app.services.llm_service import chat_options


def test_password_hashing() -> None:
    hashed = hash_password("motdepasse-solide")
    assert hashed != "motdepasse-solide"
    assert verify_password("motdepasse-solide", hashed)
    assert not verify_password("mauvais", hashed)


def test_access_token_roundtrip() -> None:
    assert decode_access_token(create_access_token("42")) == "42"
    assert decode_access_token("jeton-invalide") is None


def test_normalize_tag() -> None:
    assert normalize_tag("qwen3.5") == "qwen3.5:latest"
    assert normalize_tag(" qwen3.5:9b ") == "qwen3.5:9b"
    assert normalize_tag("hf.co/user/model") == "hf.co/user/model:latest"


def test_catalog_profiles_have_one_default_each() -> None:
    for profile in ("standard", "large"):
        entries = load_catalog(profile)
        for kind in ("strong", "fast", "embedding"):
            assert sum(e.default == kind for e in entries) == 1, (profile, kind)


def test_old_catalog_profile_names_still_work() -> None:
    settings = get_settings()
    assert settings.model_copy(update={"catalog_profile": "dev"}).catalog_key == "standard"
    assert settings.model_copy(update={"catalog_profile": "prod"}).catalog_key == "large"
    assert settings.model_copy(update={"catalog_profile": "large"}).catalog_key == "large"


def test_chat_options_only_sends_think_to_thinking_models() -> None:
    params = {"temperature": 0.5, "num_ctx": 8192, "keep_alive": "5m", "think": True}
    thinking = SimpleNamespace(params=params, capabilities=["completion", "thinking"])
    plain = SimpleNamespace(params=params, capabilities=["completion"])

    assert chat_options(thinking) == {  # type: ignore[arg-type]
        "options": {"temperature": 0.5, "num_ctx": 8192},
        "keep_alive": "5m",
        "think": True,
    }
    assert chat_options(plain)["think"] is None  # type: ignore[arg-type]


def test_recent_history_keeps_last_exchange_within_budget() -> None:
    from app.api.routes.conversations import recent_history
    from app.models.conversation import Message, MessageRole

    def msg(n: int) -> Message:
        return Message(role=MessageRole.USER, content="x" * n)

    history = [msg(3000), msg(3000), msg(1000), msg(1000), msg(500), msg(20000)]
    # num_ctx 8192 → budget 25 % = 2048 tokens ≈ 8192 caractères
    kept = recent_history(history, 8192)
    assert kept == history[-2:]  # dernier échange toujours gardé, même trop long
    assert recent_history(history[:5], 8192) == history[1:5]  # 3000+1000+1000+500 ≤ 8192
    assert recent_history([], 8192) == []


def test_library_passages_only_when_relevant() -> None:
    from app.models.knowledge import DocumentScope
    from app.services.knowledge import LIBRARY_RELEVANCE, Hit, relevant_hits

    def hit(similarity: float, scope: DocumentScope = DocumentScope.LIBRARY) -> Hit:
        return Hit(chunk_id=1, document_id=1, scope=scope, filename="a.pdf", path="a.pdf", location="",
                   context="", content="x", score=1.0, similarity=similarity, keyword=False,
                   file_modified_at=None)

    relevant = [hit(LIBRARY_RELEVANCE + 0.1), hit(0.3)]
    assert relevant_hits(relevant) == relevant  # au moins un passage proche : tout est gardé
    attachment = hit(0.2, DocumentScope.CONVERSATION)
    assert relevant_hits([hit(0.4), attachment]) == [attachment]  # sans rapport : pièce jointe seule
