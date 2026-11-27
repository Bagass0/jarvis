"""Contrat commun à tous les serveurs LLM.

Le reste de l'application ne parle qu'à cette interface : pour supporter un autre moteur
(MLX, LM Studio, vLLM…), il suffit d'écrire une nouvelle implémentation.
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    """Erreur côté serveur LLM (injoignable, modèle introuvable…), message lisible par l'utilisateur."""


@dataclass
class ProviderHealth:
    online: bool
    version: str | None = None
    error: str | None = None


@dataclass
class InstalledModel:
    tag: str
    size_bytes: int


@dataclass
class ModelInfo:
    tag: str
    capabilities: list[str] = field(default_factory=list)
    context_length: int | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None


@dataclass
class PullProgress:
    status: str
    completed: int | None = None
    total: int | None = None


@dataclass
class ChatChunk:
    content: str = ""
    thinking: str = ""
    done: bool = False


ChatMessage = dict[str, Any]  # {"role": "user" | "assistant" | "system", "content": "..."}


class LLMProvider(ABC):
    @abstractmethod
    async def health(self) -> ProviderHealth: ...

    @abstractmethod
    async def list_installed(self) -> list[InstalledModel]: ...

    @abstractmethod
    async def show(self, tag: str) -> ModelInfo: ...

    @abstractmethod
    def pull(self, tag: str) -> AsyncIterator[PullProgress]: ...

    @abstractmethod
    async def delete(self, tag: str) -> None: ...

    @abstractmethod
    def chat_stream(
        self,
        tag: str,
        messages: list[ChatMessage],
        *,
        options: dict[str, Any] | None = None,
        keep_alive: str | None = None,
        think: bool | None = None,
    ) -> AsyncIterator[ChatChunk]: ...

    @abstractmethod
    async def embed(self, tag: str, texts: list[str]) -> list[list[float]]: ...
