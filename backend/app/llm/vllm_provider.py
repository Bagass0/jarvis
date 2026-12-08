"""Implémentation vLLM (serveur Linux NVIDIA) et vllm-metal (Mac Apple Silicon).

Les deux exposent la même API, compatible OpenAI (`/v1/chat/completions`, `/v1/embeddings`).
Une instance de vLLM ne sert qu'un modèle : un « serveur » Jarvis regroupe donc plusieurs
instances, dont les adresses sont séparées par des virgules dans `base_url`
(ex. : `http://host.docker.internal:8101,http://host.docker.internal:8102`). Chaque demande est
envoyée à l'instance qui sert le modèle demandé.

- les modèles sont choisis au lancement des instances (pas de téléchargement depuis Jarvis) ;
- ils sont toujours en mémoire (rien à charger avant une question) ;
- la taille du contexte est fixée au lancement (`--max-model-len`), pas à chaque question.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.llm.provider import (
    ChatChunk,
    ChatMessage,
    InstalledModel,
    LLMProvider,
    LoadedModel,
    ModelInfo,
    ProviderError,
    ProviderHealth,
)

def split_urls(base_url: str) -> list[str]:
    return [u.strip().rstrip("/") for u in base_url.split(",") if u.strip()]


def openai_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    """Messages de Jarvis (format interne : arguments d'outil en objet, sans identifiant) -> format OpenAI.

    Différences : un appel d'outil porte un identifiant, repris par le message `tool` qui donne
    son résultat ; les arguments sont une chaîne JSON. Et les modèles de conversation (Qwen…)
    n'acceptent un message système qu'en tête : les documents que Jarvis glisse juste avant la
    question (message système) sont donc placés en tête de cette question.
    """
    out: list[dict[str, Any]] = []
    pending: list[str] = []  # identifiants des appels pas encore suivis de leur résultat
    held: list[str] = []  # messages système hors tête, en attente du prochain message utilisateur
    for n, message in enumerate(messages):
        message = dict(message)
        if message.get("role") == "system" and out:
            if len(out) == 1 and out[0]["role"] == "system":
                out[0]["content"] += "\n\n" + message["content"]  # tête : un seul message système
            else:
                held.append(message["content"])
            continue
        if message.get("role") == "user" and held:
            message["content"] = "\n\n".join([*held, message["content"]])
            held = []
        if message.get("tool_calls"):
            calls = []
            for k, call in enumerate(message["tool_calls"]):
                function = call.get("function", call)
                call_id = call.get("id") or f"call_{n}_{k}"
                pending.append(call_id)
                arguments = function.get("arguments", {})
                calls.append({
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": function["name"],
                        "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments),
                    },
                })
            message["tool_calls"] = calls
        elif message.get("role") == "tool":
            message.pop("tool_name", None)
            message["tool_call_id"] = pending.pop(0) if pending else f"call_{n}"
        out.append(message)
    if held:
        out.append({"role": "user", "content": "\n\n".join(held)})
    return out


class VllmProvider(LLMProvider):
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url = base_url
        self.urls = split_urls(base_url)
        self._routes: dict[str, str] = {}  # modèle -> instance qui le sert
        # transport : serveur simulé dans les tests
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(600, connect=5), transport=transport)

    # ------------------------------------------------------------------ utilitaires
    async def _served(self) -> list[tuple[str, dict[str, Any]]]:
        """(instance, description du modèle) pour chaque instance joignable."""

        async def one(url: str) -> list[tuple[str, dict[str, Any]]]:
            try:
                response = await self._client.get(f"{url}/v1/models", timeout=5)
                response.raise_for_status()
            except httpx.HTTPError:
                return []
            return [(url, m) for m in response.json().get("data", [])]

        found = [pair for pairs in await asyncio.gather(*(one(u) for u in self.urls)) for pair in pairs]
        self._routes = {m["id"]: url for url, m in found}
        return found

    async def _url(self, tag: str) -> str:
        if tag not in self._routes:
            await self._served()
        if tag not in self._routes:
            raise ProviderError(f"Aucune instance vLLM ne sert le modèle « {tag} ».")
        return self._routes[tag]

    def _error(self, exc: Exception, url: str) -> ProviderError:
        if isinstance(exc, httpx.HTTPStatusError):
            try:
                detail = exc.response.json().get("error", {}).get("message") or exc.response.text
            except ValueError:
                detail = exc.response.text
            return ProviderError(f"Erreur vLLM : {str(detail)[:300]}")
        return ProviderError(f"Serveur vLLM injoignable ({url}).")

    # ------------------------------------------------------------------ gestion
    async def health(self) -> ProviderHealth:
        async def one(url: str) -> tuple[str, float | None, str | None]:
            try:
                start = time.perf_counter()
                response = await self._client.get(f"{url}/version", timeout=3)
                response.raise_for_status()
                return url, (time.perf_counter() - start) * 1000, response.json().get("version")
            except (httpx.HTTPError, ValueError):
                return url, None, None

        results = await asyncio.gather(*(one(u) for u in self.urls))
        offline = [url for url, latency, _ in results if latency is None]
        latencies = [latency for _, latency, _ in results if latency is not None]
        if not latencies:
            return ProviderHealth(online=False, error="Aucune instance vLLM ne répond.")
        return ProviderHealth(
            online=True,
            version=next((v for _, _, v in results if v), None),
            latency_ms=max(latencies),
            error=f"Instances injoignables : {', '.join(offline)}" if offline else None,
        )

    async def list_installed(self) -> list[InstalledModel]:
        return [InstalledModel(tag=m["id"]) for _, m in await self._served()]

    async def running_models(self) -> list[LoadedModel]:
        # Les modèles servis sont toujours en mémoire (GPU ou mémoire unifiée du Mac)
        return [LoadedModel(tag=m["id"]) for _, m in await self._served()]

    async def show(self, tag: str) -> ModelInfo:
        model = next((m for _, m in await self._served() if m["id"] == tag), None)
        if model is None:
            raise ProviderError(f"Aucune instance vLLM ne sert le modèle « {tag} ».")
        return ModelInfo(tag=tag, context_length=model.get("max_model_len"), family=model.get("root"))

    # ------------------------------------------------------------------ inférence
    async def chat_stream(
        self,
        tag: str,
        messages: list[ChatMessage],
        *,
        options: dict[str, Any] | None = None,
        think: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        url = await self._url(tag)
        options = options or {}
        body: dict[str, Any] = {
            "model": tag,
            "messages": openai_messages(messages),
            "stream": True,
            "stream_options": {"include_usage": True},
            **{key: options[key] for key in ("temperature", "top_p") if options.get(key) is not None},
        }
        if think is not None:  # Qwen 3.x : raisonnement activé ou non par le modèle de conversation
            body["chat_template_kwargs"] = {"enable_thinking": think}
        if tools:
            body["tools"] = tools
        calls: dict[int, dict[str, str]] = {}  # appels d'outils, reçus par morceaux
        usage: dict[str, Any] = {}
        finish: str | None = None
        first: float | None = None
        try:
            async with self._client.stream("POST", f"{url}/v1/chat/completions", json=body) as response:
                if response.is_error:
                    await response.aread()
                    response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    event = json.loads(data)
                    usage = event.get("usage") or usage
                    for choice in event.get("choices") or []:
                        finish = choice.get("finish_reason") or finish
                        delta = choice.get("delta") or {}
                        for call in delta.get("tool_calls") or []:
                            slot = calls.setdefault(call.get("index", 0), {"name": "", "arguments": ""})
                            function = call.get("function") or {}
                            if function.get("name") and not slot["name"]:
                                yield ChatChunk(tool_started=function["name"])
                            slot["name"] += function.get("name") or ""
                            slot["arguments"] += function.get("arguments") or ""
                        content = delta.get("content") or ""
                        thinking = delta.get("reasoning") or delta.get("reasoning_content") or ""
                        if content or thinking:
                            first = first or time.perf_counter()
                            yield ChatChunk(content=content, thinking=thinking)
        except httpx.HTTPError as exc:
            raise self._error(exc, url) from exc
        except json.JSONDecodeError as exc:
            raise ProviderError("Réponse de vLLM illisible.") from exc

        tool_calls = []
        for slot in calls.values():
            try:
                arguments = json.loads(slot["arguments"] or "{}")
            except json.JSONDecodeError:
                arguments = {}
            tool_calls.append({"name": slot["name"], "arguments": arguments})
        yield ChatChunk(
            done=True,
            tool_calls=tool_calls,
            truncated=finish == "length",
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            eval_ms=(time.perf_counter() - first) * 1000 if first else None,
        )

    async def embed(self, tag: str, texts: list[str]) -> list[list[float]]:
        url = await self._url(tag)
        try:
            response = await self._client.post(f"{url}/v1/embeddings", json={"model": tag, "input": texts})
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise self._error(exc, url) from exc
        rows = sorted(response.json()["data"], key=lambda row: row["index"])
        return [row["embedding"] for row in rows]
