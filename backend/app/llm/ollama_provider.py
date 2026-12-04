"""Implémentation Ollama, via la bibliothèque Python officielle `ollama`."""

import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

import httpx
from ollama import AsyncClient, ResponseError

from app.llm.provider import (
    ChatChunk,
    ChatMessage,
    InstalledModel,
    LLMProvider,
    LoadedModel,
    ModelInfo,
    ProviderError,
    ProviderHealth,
    PullProgress,
)


def _ns_to_ms(value: int | None) -> float | None:
    """Ollama donne ses durées en nanosecondes."""
    return value / 1_000_000 if value else None


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = AsyncClient(host=self.base_url)

    # ------------------------------------------------------------------ utilitaires
    def _error(self, exc: Exception, tag: str | None = None) -> ProviderError:
        if isinstance(exc, ResponseError):
            if exc.status_code == 404 and tag:
                return ProviderError(f"Modèle « {tag} » introuvable sur le serveur Ollama.")
            return ProviderError(f"Erreur Ollama : {exc.error}")
        return ProviderError(f"Serveur Ollama injoignable ({self.base_url}).")

    _ERRORS = (ResponseError, ConnectionError, httpx.HTTPError)

    # ------------------------------------------------------------------ gestion
    async def health(self) -> ProviderHealth:
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                start = time.perf_counter()
                response = await client.get(f"{self.base_url}/api/version")
                latency_ms = (time.perf_counter() - start) * 1000
                response.raise_for_status()
                return ProviderHealth(
                    online=True, version=response.json().get("version"), latency_ms=latency_ms
                )
        except httpx.HTTPError as exc:
            return ProviderHealth(online=False, error=str(exc) or exc.__class__.__name__)

    async def running_models(self) -> list[LoadedModel]:
        try:
            response = await self._client.ps()
        except self._ERRORS as exc:
            raise self._error(exc) from exc
        return [
            LoadedModel(
                tag=m.model or "",
                size_bytes=int(m.size or 0),
                vram_bytes=int(getattr(m, "size_vram", 0) or 0),
            )
            for m in response.models
        ]

    async def list_installed(self) -> list[InstalledModel]:
        try:
            response = await self._client.list()
        except self._ERRORS as exc:
            raise self._error(exc) from exc
        return [
            InstalledModel(tag=m.model or "", size_bytes=m.size or 0)
            for m in response.models
            if m.model
        ]

    async def show(self, tag: str) -> ModelInfo:
        try:
            response = await self._client.show(tag)
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc

        model_info: dict[str, Any] = dict(getattr(response, "modelinfo", None) or {})
        context_length = next(
            (int(v) for k, v in model_info.items() if k.endswith(".context_length") and v),
            None,
        )
        details = getattr(response, "details", None)
        return ModelInfo(
            tag=tag,
            capabilities=list(getattr(response, "capabilities", None) or []),
            context_length=context_length,
            family=getattr(details, "family", None),
            parameter_size=getattr(details, "parameter_size", None),
            quantization=getattr(details, "quantization_level", None),
        )

    async def pull(self, tag: str) -> AsyncIterator[PullProgress]:
        try:
            # aclosing : si l'appelant s'arrête (annulation), la connexion à Ollama est fermée
            # aussitôt, ce qui interrompt le téléchargement côté serveur.
            async with aclosing(await self._client.pull(tag, stream=True)) as stream:
                async for progress in stream:
                    yield PullProgress(
                        status=progress.status or "",
                        completed=progress.completed,
                        total=progress.total,
                    )
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc

    async def delete(self, tag: str) -> None:
        try:
            await self._client.delete(tag)
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc

    # ------------------------------------------------------------------ inférence
    async def chat_stream(
        self,
        tag: str,
        messages: list[ChatMessage],
        *,
        options: dict[str, Any] | None = None,
        keep_alive: str | None = None,
        think: bool | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[ChatChunk]:
        extra: dict[str, Any] = {}
        if think is not None:
            extra["think"] = think
        if tools:
            extra["tools"] = tools
        try:
            stream = await self._client.chat(
                model=tag,
                messages=messages,
                stream=True,
                options=options or None,
                keep_alive=keep_alive,
                **extra,
            )
            async for part in stream:
                message = part.message
                chunk = ChatChunk(
                    content=message.content or "",
                    thinking=getattr(message, "thinking", None) or "",
                    done=bool(part.done),
                    tool_calls=[
                        {"name": call.function.name, "arguments": dict(call.function.arguments or {})}
                        for call in message.tool_calls or []
                    ],
                )
                if part.done:
                    chunk.prompt_tokens = getattr(part, "prompt_eval_count", None)
                    chunk.completion_tokens = getattr(part, "eval_count", None)
                    chunk.eval_ms = _ns_to_ms(getattr(part, "eval_duration", None))
                    chunk.load_ms = _ns_to_ms(getattr(part, "load_duration", None))
                yield chunk
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc

    async def load(
        self, tag: str, *, options: dict[str, Any] | None = None, keep_alive: str | None = None
    ) -> None:
        # Une conversation vide charge le modèle. Mêmes options (num_ctx) que le chat : sinon
        # Ollama le rechargerait au premier message.
        try:
            await self._client.chat(model=tag, messages=[], options=options or None, keep_alive=keep_alive)
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc

    async def embed(
        self, tag: str, texts: list[str], keep_alive: str | None = None
    ) -> list[list[float]]:
        try:
            response = await self._client.embed(model=tag, input=texts, keep_alive=keep_alive)
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc
        return [list(vector) for vector in response.embeddings]
