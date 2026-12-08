"""Fabrique d'implémentations : associe un serveur enregistré en base à son client."""

from app.llm.provider import LLMProvider
from app.llm.vllm_provider import VllmProvider
from app.models.llm import Provider, ProviderKind

_clients: dict[tuple[ProviderKind, str], LLMProvider] = {}


def get_llm_provider(provider: Provider) -> LLMProvider:
    key = (provider.kind, provider.base_url)
    if key not in _clients:
        match provider.kind:
            case ProviderKind.VLLM:
                _clients[key] = VllmProvider(provider.base_url)
            case _:
                raise ValueError(f"Type de serveur non supporté : {provider.kind}")
    return _clients[key]
