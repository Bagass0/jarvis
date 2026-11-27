"""Administration des serveurs LLM (superAdmin). Plusieurs serveurs = scalabilité."""

import asyncio

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, SuperAdminUser
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.llm import LLMModel, Provider
from app.schemas.llm import InstalledModelOut, ProviderCreate, ProviderOut, ProviderUpdate

router = APIRouter(prefix="/admin/providers", tags=["admin: serveurs"])


async def _with_status(provider: Provider) -> ProviderOut:
    out = ProviderOut.model_validate(provider)
    client = get_llm_provider(provider)
    health = await client.health()
    out.online, out.version, out.error = health.online, health.version, health.error
    if health.online:
        try:
            out.installed_count = len(await client.list_installed())
        except ProviderError:
            pass
    return out


async def _get_provider(db: DbSession, provider_id: int) -> Provider:
    provider = await db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serveur introuvable.")
    return provider


@router.get("", response_model=list[ProviderOut])
async def list_providers(db: DbSession, _: SuperAdminUser) -> list[ProviderOut]:
    providers = (await db.scalars(select(Provider).order_by(Provider.id))).all()
    return list(await asyncio.gather(*(_with_status(p) for p in providers)))


@router.post("", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
async def create_provider(payload: ProviderCreate, db: DbSession, _: SuperAdminUser) -> ProviderOut:
    provider = Provider(**payload.model_dump())
    provider.base_url = provider.base_url.rstrip("/")
    db.add(provider)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce nom de serveur existe déjà.") from exc
    return await _with_status(provider)


@router.patch("/{provider_id}", response_model=ProviderOut)
async def update_provider(
    provider_id: int, payload: ProviderUpdate, db: DbSession, _: SuperAdminUser
) -> ProviderOut:
    provider = await _get_provider(db, provider_id)
    for field, value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(provider, field, value.rstrip("/") if field == "base_url" else value)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce nom de serveur existe déjà.") from exc
    return await _with_status(provider)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(provider_id: int, db: DbSession, _: SuperAdminUser) -> Response:
    provider = await _get_provider(db, provider_id)
    count = await db.scalar(
        select(func.count()).select_from(LLMModel).where(LLMModel.provider_id == provider.id)
    )
    if count:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{count} modèle(s) sont rattachés à ce serveur : supprime-les d'abord.",
        )
    await db.delete(provider)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{provider_id}/installed", response_model=list[InstalledModelOut])
async def list_installed(provider_id: int, db: DbSession, _: SuperAdminUser) -> list[InstalledModelOut]:
    """Modèles présents sur le serveur (pour proposer de les déclarer dans Jarvis)."""
    provider = await _get_provider(db, provider_id)
    installed = await get_llm_provider(provider).list_installed()
    registered = set(
        (await db.scalars(select(LLMModel.tag).where(LLMModel.provider_id == provider.id))).all()
    )
    return [
        InstalledModelOut(tag=m.tag, size_bytes=m.size_bytes, registered=m.tag in registered)
        for m in sorted(installed, key=lambda m: m.tag)
    ]
