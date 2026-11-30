"""Serveurs LLM : état, modèles manquants et bascule du serveur principal."""

from collections.abc import Sequence

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.conversation import Conversation
from app.models.llm import LLMModel, Provider
from app.schemas.llm import MissingModelOut, ProviderOut

_DEFAULT_FIELDS = ("is_default_strong", "is_default_fast", "is_default_embedding")


class ProviderOfflineError(Exception):
    pass


async def enabled_models_by_provider(db: AsyncSession) -> dict[int, list[LLMModel]]:
    models = (await db.scalars(select(LLMModel).where(LLMModel.is_enabled.is_(True)))).all()
    grouped: dict[int, list[LLMModel]] = {}
    for model in models:
        grouped.setdefault(model.provider_id, []).append(model)
    return grouped


async def provider_status(provider: Provider, enabled_models: Sequence[LLMModel]) -> ProviderOut:
    """État d'un serveur (en ligne, version, modèles installés / manquants).

    N'utilise pas la session BDD : peut être appelé en parallèle pour plusieurs serveurs.
    """
    out = ProviderOut.model_validate(provider)
    client = get_llm_provider(provider)
    health = await client.health()
    out.online, out.version, out.error = health.online, health.version, health.error
    if not health.online:
        return out
    try:
        installed = {m.tag for m in await client.list_installed()}
    except ProviderError:
        return out
    out.installed_count = len(installed)
    out.missing_models = [
        MissingModelOut(id=m.id, tag=m.tag, display_name=m.display_name)
        for m in enabled_models
        if m.tag not in installed
    ]
    return out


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
