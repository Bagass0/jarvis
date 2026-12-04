"""Modèles disponibles pour les utilisateurs (sélecteur du chat)."""

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.llm import LLMModel, ModelCategory, Provider
from app.schemas.llm import ChatModelOut, ModelsOut
from app.services import web_search
from app.services.llm_service import chat_options, installed_by_provider

router = APIRouter(prefix="/models", tags=["models"])
logger = logging.getLogger("jarvis.models")
_loading: set[asyncio.Task[None]] = set()  # chargements en cours (références gardées)


async def _load(model: LLMModel) -> None:
    provider, keep_alive = get_llm_provider(model.provider), (model.params or {}).get("keep_alive")
    try:
        if model.category == ModelCategory.EMBEDDING:
            await provider.embed(model.tag, [""], keep_alive=keep_alive)  # un modèle d'embeddings ne « chatte » pas
        else:
            await provider.load(model.tag, options=chat_options(model)["options"], keep_alive=keep_alive)
    except ProviderError as exc:
        logger.info("Préchargement de « %s » impossible : %s", model.tag, exc)


@router.get("", response_model=ModelsOut)
async def list_chat_models(db: DbSession, _: CurrentUser) -> ModelsOut:
    models = (
        await db.scalars(
            select(LLMModel)
            .join(Provider, LLMModel.provider_id == Provider.id)
            .where(
                LLMModel.is_enabled.is_(True),
                LLMModel.category != ModelCategory.EMBEDDING,
                Provider.is_active.is_(True),
            )
            .order_by(LLMModel.display_name)
        )
    ).all()
    # Indique si chaque modèle est réellement téléchargé (le chat prévient sinon).
    installed = await installed_by_provider(m.provider for m in models)

    def to_out(model: LLMModel) -> ChatModelOut:
        out = ChatModelOut.model_validate(model)
        on_server = installed.get(model.provider_id)
        out.installed = None if on_server is None else model.tag in on_server
        out.web_auto = web_search.can_decide(model)
        return out

    return ModelsOut(
        models=[to_out(m) for m in models],
        default_strong_id=next((m.id for m in models if m.is_default_strong), None),
        default_fast_id=next((m.id for m in models if m.is_default_fast), None),
        web_search=web_search.enabled(),
    )


@router.post("/{model_id}/load", status_code=status.HTTP_202_ACCEPTED)
async def load_model(model_id: int, db: DbSession, _: CurrentUser) -> Response:
    """Charge en mémoire le modèle choisi dans le chat, et celui des embeddings (recherche dans
    les documents) : le premier message n'attend pas le chargement. Répond tout de suite."""
    model = await db.get(LLMModel, model_id)
    if model is None or not model.is_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Modèle introuvable.")
    embedding = await db.scalar(
        select(LLMModel).where(LLMModel.is_default_embedding.is_(True), LLMModel.is_enabled.is_(True))
    )
    for target in filter(None, (model, embedding)):
        task = asyncio.create_task(_load(target))
        _loading.add(task)
        task.add_done_callback(_loading.discard)
    return Response(status_code=status.HTTP_202_ACCEPTED)
