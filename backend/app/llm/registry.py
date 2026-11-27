"""Fabrique d'implémentations : associe un serveur enregistré en base à son client."""

from app.llm.ollama_provider import OllamaProvider
from app.llm.provider import LLMProvider
from app.models.llm import Provider, ProviderKind

_clients: dict[tuple[ProviderKind, str], LLMProvider] = {}


def get_llm_provider(provider: Provider) -> LLMProvider:
    key = (provider.kind, provider.base_url)
    if key not in _clients:
        match provider.kind:
            case ProviderKind.OLLAMA:
                _clients[key] = OllamaProvider(provider.base_url)
            case _:
                raise ValueError(f"Type de serveur non supporté : {provider.kind}")
    return _clients[key]


def normalize_tag(tag: str) -> str:
    """Ollama ajoute `:latest` quand aucune variante n'est précisée."""
    tag = tag.strip()
    name = tag.rsplit("/", 1)[-1]
    return tag if ":" in name else f"{tag}:latest"
