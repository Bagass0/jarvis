"""Moteur vLLM, contre un serveur simulé (deux instances : chat et embeddings)."""

import json

import httpx
import pytest

from app.llm.provider import ProviderError
from app.llm.vllm_provider import VllmProvider, openai_messages

CHAT = "http://chat:8000"
EMBED = "http://embed:8000"


def sse(*events: dict) -> bytes:
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode() + b"data: [DONE]\n\n"


def server(requests: list[dict]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if path == "/v1/models":
            name = "qwen3.5-9b" if host == "chat" else "qwen3-embedding-0.6b"
            return httpx.Response(200, json={"data": [{"id": name, "max_model_len": 16384, "root": "mlx/x"}]})
        if path == "/version":
            return httpx.Response(200, json={"version": "0.34.0"})
        body = json.loads(request.content)
        requests.append({"host": host, "path": path, **body})
        if path == "/v1/embeddings":
            data = [{"index": i, "embedding": [float(i), 1.0]} for i in range(len(body["input"]))]
            return httpx.Response(200, json={"data": list(reversed(data))})
        if body.get("tools"):  # le modèle demande une recherche, en deux morceaux
            stream = sse(
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "web_search", "arguments": '{"query": '}}]}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"salons 2027"}'}}]}}]},
            )
        else:
            stream = sse(
                {"choices": [{"delta": {"reasoning": "Je réfléchis"}}]},
                {"choices": [{"delta": {"content": "Bon"}}]},
                {"choices": [{"delta": {"content": "jour"}}]},
                {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 3}},
            )
        return httpx.Response(200, content=stream, headers={"Content-Type": "text/event-stream"})

    return httpx.MockTransport(handle)


@pytest.fixture
def setup() -> tuple[VllmProvider, list[dict]]:
    requests: list[dict] = []
    return VllmProvider(f"{CHAT}, {EMBED}/", transport=server(requests)), requests


async def test_models_are_found_on_each_instance(setup) -> None:
    provider, _ = setup
    assert provider.urls == [CHAT, EMBED]
    assert sorted(m.tag for m in await provider.list_installed()) == ["qwen3-embedding-0.6b", "qwen3.5-9b"]
    info = await provider.show("qwen3.5-9b")
    assert info.context_length == 16384
    health = await provider.health()
    assert health.online and health.version == "0.34.0"


async def test_chat_streams_thinking_content_and_usage(setup) -> None:
    provider, requests = setup
    chunks = [c async for c in provider.chat_stream(
        "qwen3.5-9b", [{"role": "user", "content": "Salut"}], options={"temperature": 0.7, "num_ctx": 8192}, think=False
    )]
    assert "".join(c.thinking for c in chunks) == "Je réfléchis"
    assert "".join(c.content for c in chunks) == "Bonjour"
    last = chunks[-1]
    assert last.done and last.prompt_tokens == 12 and last.completion_tokens == 3
    sent = requests[0]
    assert sent["host"] == "chat" and sent["temperature"] == 0.7 and "num_ctx" not in sent
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


async def test_tool_calls_are_rebuilt_from_pieces(setup) -> None:
    provider, _ = setup
    chunks = [c async for c in provider.chat_stream("qwen3.5-9b", [], tools=[{"type": "function"}])]
    assert chunks[-1].tool_calls == [{"name": "web_search", "arguments": {"query": "salons 2027"}}]


async def test_embeddings_go_to_their_instance_in_order(setup) -> None:
    provider, requests = setup
    vectors = await provider.embed("qwen3-embedding-0.6b", ["a", "b", "c"])
    assert vectors == [[0.0, 1.0], [1.0, 1.0], [2.0, 1.0]]
    assert requests[0]["host"] == "embed"


async def test_unknown_model_is_refused(setup) -> None:
    provider, _ = setup
    with pytest.raises(ProviderError, match="Aucune instance"):
        await provider.embed("inconnu", ["a"])


def test_tool_messages_get_call_ids() -> None:
    out = openai_messages([
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {"query": "x"}}}]},
        {"role": "tool", "tool_name": "web_search", "content": "résultats"},
    ])
    call = out[0]["tool_calls"][0]
    assert call["type"] == "function" and call["function"]["arguments"] == '{"query": "x"}'
    assert out[1] == {"role": "tool", "content": "résultats", "tool_call_id": call["id"]}


def test_documents_system_message_joins_the_question() -> None:
    """Qwen refuse un message système hors tête : les documents passent en tête de la question."""
    out = openai_messages([
        {"role": "system", "content": "Tu es Jarvis."},
        {"role": "system", "content": "Date."},
        {"role": "user", "content": "Bonjour"},
        {"role": "assistant", "content": "Salut"},
        {"role": "system", "content": "Documents : [1] devis"},
        {"role": "user", "content": "Combien ?"},
    ])
    assert [m["role"] for m in out] == ["system", "user", "assistant", "user"]
    assert out[0]["content"] == "Tu es Jarvis.\n\nDate."
    assert out[-1]["content"] == "Documents : [1] devis\n\nCombien ?"
