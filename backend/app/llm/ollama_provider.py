"""Implémentation Ollama, via la bibliothèque Python officielle `ollama`."""

from collections.abc import AsyncIterator
from typing import Any

import httpx
from ollama import AsyncClient, ResponseError

from app.llm.provider import (
    ChatChunk,
    ChatMessage,
    InstalledModel,
    LLMProvider,
    ModelInfo,
    ProviderError,
    ProviderHealth,
    PullProgress,
)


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
                response = await client.get(f"{self.base_url}/api/version")
                response.raise_for_status()
                return ProviderHealth(online=True, version=response.json().get("version"))
        except httpx.HTTPError as exc:
            return ProviderHealth(online=False, error=str(exc) or exc.__class__.__name__)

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
            async for progress in await self._client.pull(tag, stream=True):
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
    ) -> AsyncIterator[ChatChunk]:
        extra: dict[str, Any] = {}
        if think is not None:
            extra["think"] = think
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
                yield ChatChunk(
                    content=message.content or "",
                    thinking=getattr(message, "thinking", None) or "",
                    done=bool(part.done),
                )
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc

    async def embed(self, tag: str, texts: list[str]) -> list[list[float]]:
        try:
            response = await self._client.embed(model=tag, input=texts)
        except self._ERRORS as exc:
            raise self._error(exc, tag) from exc
        return [list(vector) for vector in response.embeddings]
