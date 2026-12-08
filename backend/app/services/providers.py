"""Serveurs LLM (vLLM) : état, modèles servis ou manquants, bascule du serveur principal."""

from collections.abc import Sequence

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.provider import LoadedModel, ProviderError, ProviderHealth
from app.llm.registry import get_llm_provider
from app.models.conversation import Conversation
from app.models.llm import LLMModel, ModelCategory, Provider
from app.schemas.llm import MissingModelOut, ProviderOut, ServerModelOut
from app.services.catalog import load_catalog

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
    """État d'un serveur (en ligne, version, modèles servis / manquants).

    N'utilise pas la session BDD : peut être appelé en parallèle pour plusieurs serveurs.
    """
    out = ProviderOut.model_validate(provider)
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
    out.installed_models = [ServerModelOut(tag=tag) for tag in sorted(installed)]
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


async def sync_vllm_models(db: AsyncSession, provider: Provider) -> list[LLMModel]:
    """vLLM : les modèles sont ceux que servent les instances. Déclare ceux qui manquent, avec
    nom, capacités et réglages du catalogue (app/catalog.yaml), et leur donne les rôles par défaut
    encore libres ; déclare aussi les modèles de chat du catalogue non servis ici (prévus pour une
    autre machine), qui peuvent prendre le rôle « Fort » (le modèle par défaut, « Rapide », doit
    tourner ici). Ne touche pas aux modèles déjà déclarés (réglages faits dans
    l'interface).
    Retourne les modèles créés ; l'appelant fait le commit."""
    client = get_llm_provider(provider)
    try:
        served = [m.tag for m in await client.list_installed()]
    except ProviderError:
        return []
    known = {
        m.tag
        for m in (await db.scalars(select(LLMModel).where(LLMModel.provider_id == provider.id))).all()
    }
    catalog = load_catalog()
    order = {entry.tag: n for n, entry in enumerate(catalog)}
    entries = {entry.tag: entry for entry in catalog}
    # Rôles déjà tenus par un modèle activé de ce serveur : on ne les reprend pas
    taken = {
        field
        for field in _DEFAULT_FIELDS
        for m in (
            await db.scalars(
                select(LLMModel).where(LLMModel.provider_id == provider.id, LLMModel.is_enabled.is_(True))
            )
        ).all()
        if getattr(m, field)
    }
    created: list[LLMModel] = []
    for tag in sorted((t for t in served if t not in known), key=lambda t: order.get(t, len(order))):
        entry = entries.get(tag)
        info = await client.show(tag)
        embedding = entry.category == ModelCategory.EMBEDDING if entry else "embed" in tag.lower()
        params = entry.params.model_dump(exclude_none=True) if entry else {}
        if not embedding and info.context_length:
            params["num_ctx"] = info.context_length  # fixé au lancement de l'instance
        model = LLMModel(
            provider_id=provider.id,
            tag=tag,
            display_name=entry.display_name if entry else tag,
            description=entry.description if entry else f"Servi par vLLM ({info.family or tag}).",
            category=ModelCategory.EMBEDDING if embedding else (entry.category if entry else ModelCategory.CHAT),
            capabilities=(entry.capabilities if entry else []) or (["embedding"] if embedding else ["completion"]),
            context_length=info.context_length,
            params=params,
            is_enabled=True,
        )
        for role in entry.defaults if entry else []:
            field = f"is_default_{role}"
            if field not in taken:
                # Un seul modèle par rôle : on le retire aux autres
                await db.execute(update(LLMModel).values({field: False}))
                setattr(model, field, True)
                taken.add(field)
                break
        db.add(model)
        created.append(model)
    # Modèles prévus pour la machine de production mais pas servis ici (ex. : Gemma 4 31B sur le
    # Mac de développement) : déclarés quand même, pour les voir et les lancer ; grisés dans le chat.
    # Seul rôle possible : « Fort » (Gemma 4 31B l'est sur toutes les machines).
    for entry in catalog:
        if entry.tag in known or entry.tag in served or entry.category != ModelCategory.CHAT:
            continue
        model = LLMModel(
            provider_id=provider.id,
            tag=entry.tag,
            display_name=entry.display_name,
            description=entry.description,
            category=entry.category,
            capabilities=entry.capabilities or ["completion"],
            params=entry.params.model_dump(exclude_none=True),
            is_enabled=True,
        )
        if "strong" in entry.defaults and "is_default_strong" not in taken:
            await db.execute(update(LLMModel).values(is_default_strong=False))
            model.is_default_strong = True
            taken.add("is_default_strong")
        db.add(model)
        created.append(model)
    return created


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
