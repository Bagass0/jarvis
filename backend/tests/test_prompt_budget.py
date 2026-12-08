"""Le prompt est ramené au contexte du modèle avant chaque appel."""

from app.llm.provider import ProviderError
from app.services import prompt_budget as pb

NUM_CTX = 8192
BUDGET = int(NUM_CTX * (1 - pb.OUTPUT_SHARE) * pb.CHARS_PER_TOKEN)


def total(messages, tools=None):
    return sum(pb._size(m) for m in messages)


def conversation(history_len=2000, docs_len=8000, question="Combien coûte le traiteur ?"):
    return [
        {"role": "system", "content": "Tu es Jarvis."},
        *(
            {"role": role, "content": f"{role} {n} " + "x" * history_len}
            for n in range(4) for role in ("user", "assistant")
        ),
        {"role": "system", "content": "Documents : " + "d" * docs_len},
        {"role": "user", "content": question},
    ]


def test_short_prompt_is_unchanged():
    messages = conversation(history_len=10, docs_len=10)
    assert pb.fit(messages, None, NUM_CTX) == messages


def test_oldest_history_goes_first():
    messages = conversation(history_len=2000, docs_len=6000)
    out = pb.fit(messages, None, NUM_CTX)
    assert total(out) <= BUDGET
    assert out[0]["content"] == "Tu es Jarvis."
    assert out[-1]["content"] == "Combien coûte le traiteur ?"
    assert "Documents" in out[-2]["content"] and pb.CUT not in out[-2]["content"]  # documents intacts
    assert "user 0" not in "".join(m["content"] for m in out)  # le plus ancien échange est parti
    assert len(messages) == 11 and pb.CUT not in messages[-2]["content"]  # original intact


def test_documents_and_tool_results_are_shortened_when_history_is_not_enough():
    messages = [
        *conversation(history_len=100, docs_len=15000),
        {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {}}}]},
        {"role": "tool", "content": "w" * 12000},
    ]
    out = pb.fit(messages, [{"type": "function", "function": {"name": "web_search"}}], NUM_CTX)
    assert total(out) <= BUDGET
    assert out[0]["content"] == "Tu es Jarvis."
    assert any(m["role"] == "user" and m["content"] == "Combien coûte le traiteur ?" for m in out)


def test_huge_pasted_question_keeps_start_and_end():
    question = "DÉBUT " + "q" * 60000 + " FIN"
    out = pb.fit(conversation(history_len=10, docs_len=10, question=question), None, NUM_CTX)
    assert total(out) <= BUDGET + 100
    assert out[-1]["content"].startswith("DÉBUT") and out[-1]["content"].endswith("FIN")


def test_server_refusal_is_recognised():
    error = ProviderError(
        "Erreur vLLM : This model's maximum context length is 8192 tokens. However, your prompt contains at "
        "least 8193 input tokens"
    )
    assert pb.too_long(error)
    assert not pb.too_long(ProviderError("Serveur vLLM injoignable"))
