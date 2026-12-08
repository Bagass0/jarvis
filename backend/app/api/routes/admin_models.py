"""Administration des modèles (superAdmin) : ajout, réglages, modèles par défaut.

Les modèles sont ceux que servent les instances vLLM : rien ne se télécharge depuis Jarvis.
"""

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, SuperAdminUser
from app.core.config import get_settings
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.llm import LLMModel, Provider
from app.schemas.llm import (
    AdminModelOut,
    LaunchStatusOut,
    ModelCreate,
    ModelParams,
    ModelUpdate,
    SetDefaultIn,
)
from app.services.llm_service import (
    InstalledMap,
    apply_model_info,
    installed_by_provider,
    set_default,
)
from app.services import model_launcher
from app.services.catalog import load_catalog

router = APIRouter(prefix="/admin/models", tags=["admin: modèles"])


def to_admin_out(model: LLMModel, installed: InstalledMap, catalog: list | None = None) -> AdminModelOut:
    on_server = installed.get(model.provider_id)
    spec = model_launcher.spec_for(model.tag, catalog)
    platform = get_settings().vllm_platform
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
        launchable=spec is not None,
        memory_gb=spec.memory_gb.get(platform) if spec and platform else None,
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
    catalog = load_catalog()
    return [to_admin_out(m, installed, catalog) for m in models]


@router.get("/launch", response_model=LaunchStatusOut)
async def launch_status(db: DbSession, _: SuperAdminUser) -> LaunchStatusOut:
    """Avancement du lancement d'un modèle de chat (ou état du modèle en cours)."""
    current = model_launcher.status()
    out = LaunchStatusOut(
        available=model_launcher.available(),
        machine_memory_gb=await model_launcher.machine_memory_gb(db),
        **(current or {}),
    )
    if out.state == "ready":
        # Modèle prêt : sa taille de contexte (fixée au lancement) est lue une fois sur le serveur
        changed = False
        for model in (await db.scalars(select(LLMModel).where(LLMModel.tag.in_(out.names)))).all():
            if model.context_length is None:
                try:
                    apply_model_info(model, await get_llm_provider(model.provider).show(model.tag))
                except ProviderError:
                    continue
                model.params = {**(model.params or {}), "num_ctx": model.context_length}
                changed = True
        if changed:
            await db.commit()
    return out


@router.post("/{model_id}/launch", response_model=LaunchStatusOut)
async def launch_model(model_id: int, db: DbSession, _: SuperAdminUser) -> LaunchStatusOut:
    """Lance ce modèle sur la machine à la place du modèle de chat en cours (arrêté, pas supprimé)."""
    model = await _get_model(db, model_id)
    try:
        current = model_launcher.launch(model)
    except model_launcher.LaunchError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LaunchStatusOut(available=True, machine_memory_gb=await model_launcher.machine_memory_gb(db), **current)


@router.post("", response_model=AdminModelOut, status_code=status.HTTP_201_CREATED)
async def create_model(payload: ModelCreate, db: DbSession, _: SuperAdminUser) -> AdminModelOut:
    provider = await db.get(Provider, payload.provider_id)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serveur introuvable.")

    tag = payload.tag.strip()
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
    # Si le modèle est déjà servi, on lit tout de suite sa taille de contexte.
    try:
        apply_model_info(model, await get_llm_provider(provider).show(tag))
    except ProviderError:
        pass  # pas encore servi : lue au premier usage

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
async def delete_model(model_id: int, db: DbSession, _: SuperAdminUser) -> Response:
    """Retire le modèle de Jarvis (l'instance vLLM qui le sert n'est pas touchée)."""
    model = await _get_model(db, model_id)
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
    """Relit la taille de contexte depuis le serveur."""
    model = await _get_model(db, model_id)
    apply_model_info(model, await get_llm_provider(model.provider).show(model.tag))
    await db.commit()
    return await _single_out(model)
