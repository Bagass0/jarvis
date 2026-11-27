"""Initialisation au démarrage : superAdmin, serveur Ollama par défaut, catalogue de modèles.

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
from app.models import LLMModel, Provider, ProviderKind, User, UserRole
from app.services.catalog import load_catalog

logger = logging.getLogger("jarvis.seed")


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

    # 2. Serveur Ollama par défaut
    provider = await db.scalar(select(Provider).order_by(Provider.id).limit(1))
    if provider is None:
        provider = Provider(
            name="Ollama principal", kind=ProviderKind.OLLAMA, base_url=settings.ollama_base_url
        )
        db.add(provider)
        await db.flush()
        logger.info("Serveur Ollama créé : %s", settings.ollama_base_url)

    # 3. Catalogue de modèles (seulement si aucun modèle n'existe)
    if not await db.scalar(select(func.count()).select_from(LLMModel)):
        entries = load_catalog(settings.catalog_profile)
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
            settings.catalog_profile,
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
