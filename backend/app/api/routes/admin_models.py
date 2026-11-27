"""Administration des modèles (superAdmin) : ajout, réglages, téléchargement, modèles par défaut."""

import asyncio
from collections.abc import AsyncIterator, Sequence

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, SuperAdminUser
from app.api.sse import sse_event, sse_response
from app.db.session import SessionLocal
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider, normalize_tag
from app.models.llm import LLMModel, Provider
from app.schemas.llm import (
    AdminModelOut,
    ModelCreate,
    ModelParams,
    ModelUpdate,
    SetDefaultIn,
)
from app.services.llm_service import apply_model_info, set_default

router = APIRouter(prefix="/admin/models", tags=["admin: modèles"])

InstalledMap = dict[int, dict[str, int] | None]  # provider_id -> {tag: taille} (None = injoignable)


async def installed_by_provider(providers: Sequence[Provider]) -> InstalledMap:
    async def fetch(provider: Provider) -> tuple[int, dict[str, int] | None]:
        try:
            installed = await get_llm_provider(provider).list_installed()
        except ProviderError:
            return provider.id, None
        return provider.id, {m.tag: m.size_bytes for m in installed}

    return dict(await asyncio.gather(*(fetch(p) for p in providers)))


def to_admin_out(model: LLMModel, installed: InstalledMap) -> AdminModelOut:
    on_server = installed.get(model.provider_id)
    return AdminModelOut(
        id=model.id,
        tag=model.tag,
        display_name=model.display_name,
        description=model.description,
        category=model.category,
        capabilities=model.capabilities or [],
        context_length=model.context_length,
        provider_id=model.provider_id,
        provider_name=model.provider.name,
        params=ModelParams.model_validate(model.params or {}),
        is_enabled=model.is_enabled,
        is_default_strong=model.is_default_strong,
        is_default_fast=model.is_default_fast,
        is_default_embedding=model.is_default_embedding,
        installed=None if on_server is None else model.tag in on_server,
        size_bytes=None if on_server is None else on_server.get(model.tag),
    )


async def _get_model(db: DbSession, model_id: int) -> LLMModel:
    model = await db.get(LLMModel, model_id)
    if model is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle introuvable.")
    return model


async def _single_out(model: LLMModel) -> AdminModelOut:
    return to_admin_out(model, await installed_by_provider([model.provider]))


@router.get("", response_model=list[AdminModelOut])
async def list_models(db: DbSession, _: SuperAdminUser) -> list[AdminModelOut]:
    models = (await db.scalars(select(LLMModel).order_by(LLMModel.provider_id, LLMModel.id))).all()
    providers = (await db.scalars(select(Provider))).all()
    installed = await installed_by_provider(providers)
    return [to_admin_out(m, installed) for m in models]


@router.post("", response_model=AdminModelOut, status_code=status.HTTP_201_CREATED)
async def create_model(payload: ModelCreate, db: DbSession, _: SuperAdminUser) -> AdminModelOut:
    provider = await db.get(Provider, payload.provider_id)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serveur introuvable.")

    tag = normalize_tag(payload.tag)
    model = LLMModel(
        provider=provider,
        tag=tag,
        display_name=payload.display_name.strip() or tag,
        description=payload.description,
        category=payload.category,
        capabilities=[],
        params=payload.params.model_dump(exclude_none=True),
        is_enabled=payload.is_enabled,
    )
    # Si le modèle est déjà installé sur le serveur, on lit tout de suite ses capacités.
    try:
        apply_model_info(model, await get_llm_provider(provider).show(tag))
    except ProviderError:
        pass  # pas encore téléchargé : les infos seront lues après le téléchargement

    db.add(model)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"« {tag} » est déjà déclaré sur ce serveur."
        ) from exc
    return await _single_out(model)


@router.patch("/{model_id}", response_model=AdminModelOut)
async def update_model(
    model_id: int, payload: ModelUpdate, db: DbSession, _: SuperAdminUser
) -> AdminModelOut:
    model = await _get_model(db, model_id)
    data = payload.model_dump(exclude_unset=True)
    if "params" in data and payload.params is not None:
        model.params = payload.params.model_dump(exclude_none=True)
    for field in ("display_name", "description", "category", "is_enabled"):
        if field in data and data[field] is not None:
            setattr(model, field, data[field])
    if payload.is_enabled is False:
        # Un modèle désactivé ne peut plus être un modèle par défaut.
        model.is_default_strong = model.is_default_fast = model.is_default_embedding = False
    await db.commit()
    return await _single_out(model)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_model(
    model_id: int, db: DbSession, _: SuperAdminUser, delete_from_server: bool = False
) -> Response:
    """Retire le modèle de Jarvis. `delete_from_server=true` libère aussi l'espace disque d'Ollama."""
    model = await _get_model(db, model_id)
    if delete_from_server:
        try:
            await get_llm_provider(model.provider).delete(model.tag)
        except ProviderError as exc:
            if "introuvable" not in str(exc):
                raise
    await db.delete(model)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{model_id}/default", response_model=AdminModelOut)
async def make_default(
    model_id: int, payload: SetDefaultIn, db: DbSession, _: SuperAdminUser
) -> AdminModelOut:
    model = await _get_model(db, model_id)
    try:
        await set_default(db, model, payload.kind)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    await db.commit()
    return await _single_out(model)


@router.post("/{model_id}/refresh", response_model=AdminModelOut)
async def refresh_model(model_id: int, db: DbSession, _: SuperAdminUser) -> AdminModelOut:
    """Relit les capacités et la taille de contexte depuis le serveur."""
    model = await _get_model(db, model_id)
    apply_model_info(model, await get_llm_provider(model.provider).show(model.tag))
    await db.commit()
    return await _single_out(model)


@router.post("/{model_id}/pull")
async def pull_model(model_id: int, db: DbSession, _: SuperAdminUser):
    """Télécharge le modèle sur son serveur, avec la progression en continu (SSE).

    Événements : `progress` (status, completed, total)* → `done` (ou `error`).
    Si la connexion est coupée, Ollama garde les morceaux déjà téléchargés : relancer reprend.
    """
    model = await _get_model(db, model_id)
    provider = get_llm_provider(model.provider)
    tag = model.tag

    async def generate() -> AsyncIterator[str]:
        try:
            async for progress in provider.pull(tag):
                yield sse_event(
                    {
                        "type": "progress",
                        "status": progress.status,
                        "completed": progress.completed,
                        "total": progress.total,
                    }
                )
            info = await provider.show(tag)
            async with SessionLocal() as session:
                stored = await session.get(LLMModel, model_id)
                if stored is not None:
                    apply_model_info(stored, info)
                    await session.commit()
            yield sse_event({"type": "done"})
        except ProviderError as exc:
            yield sse_event({"type": "error", "message": str(exc)})

    return sse_response(generate())
