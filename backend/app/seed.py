"""Initialisation au démarrage : superAdmin, serveurs Ollama, catalogue de modèles.

Idempotent : ne crée que ce qui n'existe pas encore. Lancé par scripts/entrypoint.sh
(`python -m app.seed`) avant le serveur web, pour éviter les doublons avec plusieurs workers.
"""

import asyncio
import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.llm.registry import get_llm_provider
from app.models import LLMModel, Provider, ProviderConfigKey, ProviderKind, User, UserRole
from app.models.monitoring import EventLevel
from app.services.catalog import load_catalog
from app.services.monitoring import add_event

logger = logging.getLogger("jarvis.seed")


async def sync_config_providers(db: AsyncSession) -> Provider:
    """Crée ou met à jour les serveurs déclarés par la configuration ; retourne le principal.

    - « Ollama Docker » : le conteneur du docker-compose (OLLAMA_BASE_URL) ;
    - « Ollama Mac (GPU) » : l'Ollama installé sur la machine hôte (OLLAMA_HOST_URL, dev).
    Le serveur utilisé (principal) se choisit ensuite dans l'interface ; au tout premier
    démarrage, on prend celui du Mac s'il répond déjà (bien plus rapide), sinon Docker.
    """
    settings = get_settings()
    declared = [
        (
            ProviderConfigKey.DOCKER,
            "Ollama Docker",
            settings.ollama_base_url,
            "Conteneur Docker. Sur Mac : processeur uniquement (lent). "
            "Sur Linux avec GPU NVIDIA : rapide."
            if settings.is_dev
            else "Conteneur Docker avec GPU NVIDIA."
            if settings.ollama_docker_gpu
            else "Conteneur Docker, sans GPU : processeur uniquement (lent).",
        ),
        (
            ProviderConfigKey.HOST,
            "Ollama Mac (GPU)",
            settings.ollama_host_url,
            "Application Ollama installée sur le Mac : utilise le GPU (rapide).",
        ),
    ]
    synced: dict[ProviderConfigKey, Provider] = {}
    for key, name, url, description in declared:
        if not url:
            continue
        url = url.rstrip("/")
        provider = await db.scalar(select(Provider).where(Provider.config_key == key))
        if provider is None:
            # Base existante : on « adopte » un serveur du même nom, ou l'ancien serveur unique.
            provider = await db.scalar(select(Provider).where(Provider.name == name))
            if provider is None and key == ProviderConfigKey.DOCKER:
                provider = await db.scalar(
                    select(Provider).where(Provider.name == "Ollama principal")
                )
                if provider is not None:
                    provider.name = name
        if provider is None:
            provider = Provider(name=name, kind=ProviderKind.OLLAMA, base_url=url)
            db.add(provider)
            logger.info("Serveur créé : %s (%s)", name, url)
        elif provider.base_url != url:
            logger.info("Serveur %s : %s → %s", provider.name, provider.base_url, url)
        provider.config_key = key
        provider.base_url = url
        provider.description = description
        synced[key] = provider
    await db.flush()

    primary = await db.scalar(select(Provider).where(Provider.is_primary.is_(True)))
    if primary is None:
        host = synced.get(ProviderConfigKey.HOST)
        if host is not None and (await get_llm_provider(host).health()).online:
            primary = host
        else:
            primary = synced.get(ProviderConfigKey.DOCKER) or await db.scalar(
                select(Provider).order_by(Provider.id).limit(1)
            )
        if primary is None:
            raise RuntimeError("Aucun serveur Ollama configuré (OLLAMA_BASE_URL).")
        primary.is_primary = True
        primary.is_active = True
        logger.info("Serveur utilisé par Jarvis : %s", primary.name)
    return primary


async def seed(db: AsyncSession) -> None:
    settings = get_settings()

    # 1. Premier superAdmin
    email = settings.superadmin_email.strip().lower()
    if await db.scalar(select(User).where(User.email == email)) is None:
        db.add(
            User(
                email=email,
                full_name="Super Admin",
                hashed_password=hash_password(settings.superadmin_password),
                role=UserRole.SUPERADMIN,
            )
        )
        logger.info("SuperAdmin créé : %s", email)

    # 2. Serveurs Ollama de la configuration
    provider = await sync_config_providers(db)
    await add_event(db, EventLevel.INFO, "api", "API démarrée.")

    # 3. Catalogue de modèles (seulement si aucun modèle n'existe)
    if not await db.scalar(select(func.count()).select_from(LLMModel)):
        entries = load_catalog(settings.catalog_key)
        for entry in entries:
            db.add(
                LLMModel(
                    provider_id=provider.id,
                    tag=entry.tag,
                    display_name=entry.display_name,
                    description=entry.description,
                    category=entry.category,
                    capabilities=[],
                    params=entry.params.model_dump(exclude_none=True),
                    is_enabled=entry.enabled,
                    is_default_strong=entry.default == "strong",
                    is_default_fast=entry.default == "fast",
                    is_default_embedding=entry.default == "embedding",
                )
            )
        logger.info(
            "Catalogue « %s » inséré : %s",
            settings.catalog_key,
            ", ".join(e.tag for e in entries),
        )

    await db.commit()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    async with SessionLocal() as db:
        await seed(db)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
