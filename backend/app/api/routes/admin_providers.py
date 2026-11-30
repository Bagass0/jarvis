"""Administration des serveurs LLM (superAdmin) : état, bascule du serveur principal, ajout."""

import asyncio

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, SuperAdminUser
from app.llm.registry import get_llm_provider
from app.models.llm import LLMModel, Provider
from app.schemas.llm import (
    ActivationOut,
    DownloadOut,
    InstalledModelOut,
    ProviderCreate,
    ProviderOut,
    ProviderUpdate,
)
from app.services.jobs import enqueue_pull, to_download_out
from app.services.providers import (
    ProviderOfflineError,
    activate_provider,
    enabled_models_by_provider,
    provider_status,
)

router = APIRouter(prefix="/admin/providers", tags=["admin: serveurs"])


async def _get_provider(db: DbSession, provider_id: int) -> Provider:
    provider = await db.get(Provider, provider_id)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serveur introuvable.")
    return provider


async def _status(db: DbSession, provider: Provider) -> ProviderOut:
    models = (await enabled_models_by_provider(db)).get(provider.id, [])
    return await provider_status(provider, models)


@router.get("", response_model=list[ProviderOut])
async def list_providers(db: DbSession, _: SuperAdminUser) -> list[ProviderOut]:
    providers = (
        await db.scalars(select(Provider).order_by(Provider.is_primary.desc(), Provider.id))
    ).all()
    models = await enabled_models_by_provider(db)
    return list(
        await asyncio.gather(*(provider_status(p, models.get(p.id, [])) for p in providers))
    )


@router.post("", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
async def create_provider(payload: ProviderCreate, db: DbSession, _: SuperAdminUser) -> ProviderOut:
    provider = Provider(**payload.model_dump(), description="")
    provider.base_url = provider.base_url.rstrip("/")
    db.add(provider)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce nom de serveur existe déjà.") from exc
    return await _status(db, provider)


@router.patch("/{provider_id}", response_model=ProviderOut)
async def update_provider(
    provider_id: int, payload: ProviderUpdate, db: DbSession, _: SuperAdminUser
) -> ProviderOut:
    provider = await _get_provider(db, provider_id)
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    if "base_url" in data:
        data["base_url"] = data["base_url"].rstrip("/")
        if provider.config_key and data["base_url"] != provider.base_url:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "L'adresse de ce serveur est définie par la configuration (.env).",
            )
    if data.get("is_active") is False and provider.is_primary:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "C'est le serveur utilisé par Jarvis : bascule d'abord sur un autre serveur.",
        )
    for field, value in data.items():
        setattr(provider, field, value)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce nom de serveur existe déjà.") from exc
    return await _status(db, provider)


@router.delete("/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(provider_id: int, db: DbSession, _: SuperAdminUser) -> Response:
    provider = await _get_provider(db, provider_id)
    if provider.config_key:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Ce serveur est défini par la configuration : désactive-le plutôt.",
        )
    if provider.is_primary:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "C'est le serveur utilisé par Jarvis : bascule d'abord sur un autre serveur.",
        )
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


@router.post("/{provider_id}/activate", response_model=ActivationOut)
async def activate(provider_id: int, db: DbSession, _: SuperAdminUser) -> ActivationOut:
    """Bascule : Jarvis utilise désormais ce serveur, et y rattache les modèles."""
    provider = await _get_provider(db, provider_id)
    try:
        moved = await activate_provider(db, provider)
    except ProviderOfflineError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return ActivationOut(provider=await _status(db, provider), moved=moved)


@router.post("/{provider_id}/pull-missing", response_model=list[DownloadOut])
async def pull_missing(provider_id: int, db: DbSession, _: SuperAdminUser) -> list[DownloadOut]:
    """Lance en arrière-plan le téléchargement des modèles activés absents de ce serveur."""
    provider = await _get_provider(db, provider_id)
    out = await _status(db, provider)
    if out.missing_models is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"« {provider.name} » est injoignable.")
    jobs = [await enqueue_pull(db, provider.id, m.tag, m.id) for m in out.missing_models]
    await db.commit()
    return await to_download_out(db, jobs)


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
