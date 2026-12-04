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
    latency_ms: float | None = None  # temps de réponse du serveur


@dataclass
class LoadedModel:
    """Modèle actuellement chargé en mémoire par le serveur."""

    tag: str
    size_bytes: int  # mémoire totale occupée
    vram_bytes: int  # part en mémoire GPU (0 = tout sur le processeur)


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
    # Outils que le modèle demande d'appeler : [{"name": "web_search", "arguments": {...}}]
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    # Statistiques fournies avec le dernier morceau (done=True)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    eval_ms: float | None = None  # durée de génération des tokens de réponse
    load_ms: float | None = None  # durée de chargement du modèle


ChatMessage = dict[str, Any]  # {"role": "user" | "assistant" | "system", "content": "..."}


class LLMProvider(ABC):
    @abstractmethod
    async def health(self) -> ProviderHealth: ...

    @abstractmethod
    async def list_installed(self) -> list[InstalledModel]: ...

    @abstractmethod
    async def running_models(self) -> list[LoadedModel]: ...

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
        tools: list[dict[str, Any]] | None = None,  # outils proposés au modèle (format Ollama/OpenAI)
    ) -> AsyncIterator[ChatChunk]: ...

    @abstractmethod
    async def load(
        self, tag: str, *, options: dict[str, Any] | None = None, keep_alive: str | None = None
    ) -> None:
        """Charge le modèle en mémoire sans rien générer (le prochain message part tout de suite)."""

    @abstractmethod
    async def embed(
        self, tag: str, texts: list[str], keep_alive: str | None = None
    ) -> list[list[float]]: ...
