"""Initialisation au démarrage : superAdmin, serveur vLLM et ses modèles (catalogue).

Idempotent : ne crée que ce qui n'existe pas encore. Lancé par scripts/entrypoint.sh
(`python -m app.seed`) avant le serveur web, pour éviter les doublons avec plusieurs workers.
"""

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal, engine
from app.models import Provider, ProviderConfigKey, ProviderKind, User, UserRole
from app.models.monitoring import EventLevel
from app.services.monitoring import add_event
from app.services.providers import sync_vllm_models

logger = logging.getLogger("jarvis.seed")


async def sync_config_provider(db: AsyncSession) -> Provider | None:
    """Crée ou met à jour le serveur « vLLM » déclaré par la configuration (VLLM_URLS) ; il devient
    le serveur utilisé par Jarvis s'il n'y en a pas d'autre. Retourne le serveur principal."""
    settings = get_settings()
    urls = ",".join(u.strip().rstrip("/") for u in (settings.vllm_urls or "").split(",") if u.strip())
    if urls:
        provider = await db.scalar(select(Provider).where(Provider.config_key == ProviderConfigKey.VLLM))
        if provider is None:
            provider = await db.scalar(select(Provider).where(Provider.name == "vLLM"))
        if provider is None:
            provider = Provider(name="vLLM", kind=ProviderKind.VLLM, base_url=urls)
            db.add(provider)
            logger.info("Serveur créé : vLLM (%s)", urls)
        elif provider.base_url != urls:
            logger.info("Serveur vLLM : %s → %s", provider.base_url, urls)
        provider.config_key = ProviderConfigKey.VLLM
        provider.base_url = urls
        provider.description = (
            "Instances vLLM, une par modèle (vllm-metal sur Mac, vLLM sur GPU NVIDIA) : "
            "plusieurs utilisateurs servis en parallèle."
        )
        await db.flush()
    primary = await db.scalar(select(Provider).where(Provider.is_primary.is_(True)))
    if primary is None:
        primary = await db.scalar(select(Provider).order_by(Provider.id).limit(1))
        if primary is None:
            logger.warning("Aucun serveur de modèles configuré (VLLM_URLS) : le chat ne répondra pas.")
            return None
        primary.is_primary = primary.is_active = True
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

    # 2. Serveur de la configuration ; ses modèles sont découverts sur les instances vLLM, avec
    # les noms, capacités et réglages du catalogue (app/catalog.yaml)
    provider = await sync_config_provider(db)
    if provider is not None:
        created = await sync_vllm_models(db, provider)
        if created:
            logger.info("Modèles déclarés : %s", ", ".join(m.tag for m in created))
    await add_event(db, EventLevel.INFO, "api", "API démarrée.")

    await db.commit()


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    async with SessionLocal() as db:
        await seed(db)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
