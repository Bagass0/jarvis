"""Le prompt tient toujours dans le contexte du modèle, avec de la place pour la réponse.

Le prompt cumule consignes, outils, historique, passages des documents et pages web : chacun a sa
part, mais leur somme (et un français plus coûteux en tokens que prévu) peut dépasser le contexte
du modèle, que le serveur refuse alors. Juste avant chaque appel, `fit` vérifie le total et,
s'il dépasse, retire d'abord les plus anciens échanges, puis raccourcit les plus longs documents
ou résultats d'outils, et en dernier recours la question elle-même (texte collé très long).
"""

import json
from typing import Any

CHARS_PER_TOKEN = 3  # prudent : le français, les chiffres et le Markdown coûtent plus que 4 car./token
OUTPUT_SHARE = 0.3  # part du contexte gardée pour la réponse (réflexion comprise)
FILE_OUTPUT_SHARE = 0.5  # quand le modèle peut fabriquer un fichier : il écrit tout son contenu
PER_MESSAGE = 16  # balises du modèle de conversation autour de chaque message (en caractères)
KEEP = 600  # longueur gardée au minimum d'un texte raccourci
CUT = "\n[… passage raccourci : contexte du modèle plein …]\n"


def _size(message: dict[str, Any]) -> int:
    calls = message.get("tool_calls")
    return len(message.get("content") or "") + (len(json.dumps(calls, ensure_ascii=False)) if calls else 0) + PER_MESSAGE


def too_long(error: Exception) -> bool:
    """Le serveur a-t-il refusé le prompt parce qu'il dépasse le contexte du modèle ?"""
    text = str(error).lower()
    return "context length" in text or "maximum context" in text or "too long" in text


def _shorten(message: dict[str, Any], by: int, keep_end: bool = False) -> int:
    """Retire `by` caractères (au plus) d'un message ; renvoie le nombre retiré."""
    text = message["content"]
    removable = len(text) - KEEP
    if removable <= len(CUT):
        return 0
    cut = min(by + len(CUT), removable)
    if keep_end:  # question collée : on garde le début et la fin
        head = (len(text) - cut) // 2
        message["content"] = text[:head] + CUT + text[head + cut:]
    else:
        message["content"] = text[: len(text) - cut] + CUT
    return cut - len(CUT)


def fit(
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    num_ctx: int,
    share: float = 1.0,
    output_share: float = OUTPUT_SHARE,
) -> list[dict[str, Any]]:
    """Copie des messages ramenée au budget (`share` < 1 : marge supplémentaire après un refus)."""
    out = [dict(m) for m in messages]
    budget = int(num_ctx * (1 - output_share) * share * CHARS_PER_TOKEN)
    fixed = len(json.dumps(tools, ensure_ascii=False)) if tools else 0
    over = fixed + sum(_size(m) for m in out) - budget
    if over <= 0:
        return out

    question = max(i for i, m in enumerate(out) if m["role"] == "user")
    # 1. Les plus anciens échanges (entre les consignes de tête et la question)
    first = next((i for i, m in enumerate(out) if m["role"] != "system"), question)
    while over > 0 and first < question and out[first]["role"] in ("user", "assistant"):
        over -= _size(out.pop(first))
        question -= 1
    # 2. Les plus longs documents et résultats d'outils (jamais les consignes de tête)
    while over > 0:
        candidates = [
            m for i, m in enumerate(out)
            if i >= first and i != question and m["role"] in ("system", "tool", "assistant")
            and len(m.get("content") or "") > KEEP + len(CUT)
        ]
        if not candidates:
            break
        removed = _shorten(max(candidates, key=lambda m: len(m["content"])), over)
        if removed <= 0:
            break
        over -= removed
    # 3. En dernier recours, la question (texte collé très long)
    if over > 0:
        _shorten(out[question], over, keep_end=True)
    return out
