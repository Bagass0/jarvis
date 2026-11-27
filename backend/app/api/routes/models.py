"""Modèles disponibles pour les utilisateurs (sélecteur du chat)."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models.llm import LLMModel, ModelCategory, Provider
from app.schemas.llm import ChatModelOut, ModelsOut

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
    return ModelsOut(
        models=[ChatModelOut.model_validate(m) for m in models],
        default_strong_id=next((m.id for m in models if m.is_default_strong), None),
        default_fast_id=next((m.id for m in models if m.is_default_fast), None),
    )
