"""Modèles disponibles pour les utilisateurs (sélecteur du chat)."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.llm import LLMModel, ModelCategory, Provider
from app.schemas.llm import ChatModelOut, ModelsOut
from app.services import web_search
from app.services.llm_service import installed_by_provider

router = APIRouter(prefix="/models", tags=["models"])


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
    # Indique si chaque modèle est réellement servi (le chat prévient sinon).
    installed = await installed_by_provider(m.provider for m in models)

    def to_out(model: LLMModel) -> ChatModelOut:
        out = ChatModelOut.model_validate(model)
        on_server = installed.get(model.provider_id)
        out.installed = None if on_server is None else model.tag in on_server
        out.web_auto = web_search.can_decide(model)
        if (model.params or {}).get("think") is False:  # réflexion coupée : pas d'ampoule
            out.capabilities = [c for c in out.capabilities if c != "thinking"]
        return out

    return ModelsOut(
        models=[to_out(m) for m in models],
        default_strong_id=next((m.id for m in models if m.is_default_strong), None),
        default_fast_id=next((m.id for m in models if m.is_default_fast), None),
        web_search=web_search.enabled(),
    )
