"""Contrat commun aux serveurs LLM (aujourd'hui vLLM : app/llm/vllm_provider.py).

Le reste de l'application ne parle qu'à cette interface : pour supporter un autre moteur,
il suffit d'écrire une nouvelle implémentation.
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
    """Modèle en mémoire sur le serveur (avec vLLM : tous les modèles servis)."""

    tag: str


@dataclass
class InstalledModel:
    """Modèle servi par le serveur."""

    tag: str


@dataclass
class ModelInfo:
    tag: str
    capabilities: list[str] = field(default_factory=list)
    context_length: int | None = None
    family: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None


@dataclass
class ChatChunk:
    content: str = ""
    thinking: str = ""
    done: bool = False
    # Outils que le modèle demande d'appeler : [{"name": "web_search", "arguments": {...}}]
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_started: str = ""  # nom d'un outil que le modèle commence à appeler (arguments en cours d'écriture)
    # Statistiques fournies avec le dernier morceau (done=True)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    eval_ms: float | None = None  # durée de génération des tokens de réponse
    truncated: bool = False  # réponse coupée : contexte du modèle plein (dernier morceau)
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
    def chat_stream(
        self,
        tag: str,
        messages: list[ChatMessage],
        *,
        options: dict[str, Any] | None = None,
        think: bool | None = None,
        tools: list[dict[str, Any]] | None = None,  # outils proposés au modèle (format OpenAI)
    ) -> AsyncIterator[ChatChunk]: ...

    @abstractmethod
    async def embed(self, tag: str, texts: list[str]) -> list[list[float]]: ...
