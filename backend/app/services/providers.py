"""Serveurs LLM : état, modèles manquants et bascule du serveur principal."""

from collections.abc import Sequence

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from urllib.parse import urlparse

from app.core.config import get_settings
from app.llm.provider import LoadedModel, ProviderError, ProviderHealth
from app.llm.registry import get_llm_provider
from app.models.conversation import Conversation
from app.models.job import Job
from app.models.llm import LLMModel, Provider, ProviderConfigKey
from app.schemas.llm import MissingModelOut, ProviderOut, ServerModelOut
from app.services.jobs import enqueue_pull

_DEFAULT_FIELDS = ("is_default_strong", "is_default_fast", "is_default_embedding")


class ProviderOfflineError(Exception):
    pass


async def enabled_models_by_provider(db: AsyncSession) -> dict[int, list[LLMModel]]:
    models = (await db.scalars(select(LLMModel).where(LLMModel.is_enabled.is_(True)))).all()
    grouped: dict[int, list[LLMModel]] = {}
    for model in models:
        grouped.setdefault(model.provider_id, []).append(model)
    return grouped


def storage_location(provider: Provider) -> str:
    """Où un serveur range ses modèles. Chaque serveur a les siens : rien n'est partagé."""
    if provider.config_key == ProviderConfigKey.DOCKER:
        if get_settings().is_dev:
            return (
                "Dans Docker (volume « ollama_models » du projet) : conservés par « docker compose down », "
                "effacés par « docker compose down -v »."
            )
        return "Dans le volume Docker « ollama_models » du serveur."
    if provider.config_key == ProviderConfigKey.HOST:
        return "Sur le Mac, dans le dossier ~/.ollama/models (indépendant de Docker et de Jarvis)."
    host = urlparse(provider.base_url).hostname or provider.base_url
    return f"Sur la machine {host}, dans son propre dossier Ollama."


async def provider_status(provider: Provider, enabled_models: Sequence[LLMModel]) -> ProviderOut:
    """État d'un serveur (en ligne, version, modèles installés / manquants).

    N'utilise pas la session BDD : peut être appelé en parallèle pour plusieurs serveurs.
    """
    out = ProviderOut.model_validate(provider)
    out.storage = storage_location(provider)
    client = get_llm_provider(provider)
    health = await client.health()
    out.online, out.version, out.error = health.online, health.version, health.error
    if not health.online:
        return out
    try:
        models = await client.list_installed()
    except ProviderError:
        return out
    installed = {m.tag for m in models}
    out.installed_count = len(installed)
    out.installed_models = [
        ServerModelOut(tag=m.tag, size_bytes=m.size_bytes) for m in sorted(models, key=lambda m: m.tag)
    ]
    out.installed_bytes = sum(m.size_bytes for m in models)
    out.missing_models = [
        MissingModelOut(id=m.id, tag=m.tag, display_name=m.display_name)
        for m in enabled_models
        if m.tag not in installed
    ]
    return out


async def enqueue_missing_models(db: AsyncSession, provider: Provider) -> list[Job] | None:
    """Programme le téléchargement des modèles activés absents de ce serveur (sans doublon).

    Retourne None si le serveur est injoignable. L'appelant fait le commit.
    """
    models = (await enabled_models_by_provider(db)).get(provider.id, [])
    status = await provider_status(provider, models)
    if status.missing_models is None:
        return None
    return [await enqueue_pull(db, provider.id, m.tag, m.id) for m in status.missing_models]


async def activate_provider(db: AsyncSession, target: Provider) -> int:
    """Fait de `target` le serveur principal et y rattache les modèles de l'ancien principal.

    Si le serveur cible déclare déjà un modèle du même tag, les deux sont fusionnés (on garde
    celui de la cible, avec les drapeaux « par défaut » de l'autre). Retourne le nombre de
    modèles rattachés au nouveau serveur.
    """
    health = await get_llm_provider(target).health()
    if not health.online:
        raise ProviderOfflineError(
            f"« {target.name} » est hors ligne : impossible de l'utiliser pour l'instant."
        )

    current = await db.scalar(select(Provider).where(Provider.is_primary.is_(True)))
    moved = 0
    if current is not None and current.id != target.id:
        old_models = (
            await db.scalars(select(LLMModel).where(LLMModel.provider_id == current.id))
        ).all()
        twins = {
            m.tag: m
            for m in (
                await db.scalars(select(LLMModel).where(LLMModel.provider_id == target.id))
            ).all()
        }
        for model in old_models:
            twin = twins.get(model.tag)
            if twin is None:
                model.provider = target
            else:
                for field in _DEFAULT_FIELDS:
                    if getattr(model, field):
                        setattr(twin, field, True)
                twin.is_enabled = twin.is_enabled or model.is_enabled
                await db.execute(
                    update(Conversation)
                    .where(Conversation.model_id == model.id)
                    .values(model_id=twin.id)
                )
                await db.delete(model)
            moved += 1
        current.is_primary = False

    target.is_primary = True
    target.is_active = True
    await db.commit()
    return moved


async def probe(provider: Provider) -> tuple[ProviderHealth, list[LoadedModel]]:
    """État d'un serveur : joignable (temps de réponse) et modèles chargés en mémoire."""
    client = get_llm_provider(provider)
    health = await client.health()
    loaded: list[LoadedModel] = []
    if health.online:
        try:
            loaded = await client.running_models()
        except ProviderError:
            pass
    return health, loaded
