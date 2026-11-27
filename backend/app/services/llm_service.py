"""Logique métier autour des modèles : choix du modèle, réglages, modèles par défaut."""

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.provider import ModelInfo
from app.models.llm import LLMModel, ModelCategory, Provider
from app.schemas.llm import DefaultKind, ModelParams

SYSTEM_PROMPT = (
    "Tu es Jarvis, un assistant IA personnel qui fonctionne entièrement en local. "
    "Réponds en français par défaut (ou dans la langue de l'utilisateur), de façon claire, "
    "précise et structurée. Utilise le Markdown quand c'est utile (listes, tableaux, code)."
)

_DEFAULT_FIELD = {
    DefaultKind.STRONG: "is_default_strong",
    DefaultKind.FAST: "is_default_fast",
    DefaultKind.EMBEDDING: "is_default_embedding",
}


class ModelNotAvailableError(Exception):
    """Aucun modèle utilisable (désactivé, supprimé, aucun modèle par défaut…)."""


def _usable_for_chat(model: LLMModel | None) -> bool:
    return (
        model is not None
        and model.is_enabled
        and model.category != ModelCategory.EMBEDDING
        and model.provider.is_active
    )


async def resolve_chat_model(db: AsyncSession, model_id: int | None) -> LLMModel:
    """Modèle demandé, sinon « Fort » par défaut, sinon « Rapide », sinon le premier disponible."""
    if model_id is not None:
        model = await db.get(LLMModel, model_id)
        if not _usable_for_chat(model):
            raise ModelNotAvailableError("Ce modèle n'est pas disponible.")
        assert model is not None
        return model

    candidates = (
        await db.scalars(
            select(LLMModel)
            .join(Provider, LLMModel.provider_id == Provider.id)
            .where(
                LLMModel.is_enabled.is_(True),
                LLMModel.category != ModelCategory.EMBEDDING,
                Provider.is_active.is_(True),
            )
            .order_by(
                LLMModel.is_default_strong.desc(),
                LLMModel.is_default_fast.desc(),
                LLMModel.id,
            )
            .limit(1)
        )
    ).first()
    if candidates is None:
        raise ModelNotAvailableError(
            "Aucun modèle de chat disponible. Un superAdmin doit en activer un."
        )
    return candidates


def chat_options(model: LLMModel) -> dict[str, Any]:
    """Convertit les réglages stockés en paramètres d'appel au serveur LLM."""
    params = ModelParams.model_validate(model.params or {})
    options = {
        key: value
        for key, value in {
            "temperature": params.temperature,
            "top_p": params.top_p,
            "num_ctx": params.num_ctx,
        }.items()
        if value is not None
    }
    # On ne transmet `think` qu'aux modèles qui savent raisonner (sinon Ollama renvoie une erreur).
    think = params.think if "thinking" in (model.capabilities or []) else None
    return {"options": options, "keep_alive": params.keep_alive, "think": think}


def apply_model_info(model: LLMModel, info: ModelInfo) -> None:
    model.capabilities = info.capabilities
    model.context_length = info.context_length


async def set_default(db: AsyncSession, model: LLMModel, kind: DefaultKind) -> None:
    """Un seul modèle par défaut par type : on retire le drapeau des autres."""
    if kind == DefaultKind.EMBEDDING and model.category != ModelCategory.EMBEDDING:
        raise ValueError("Seul un modèle d'embeddings peut être le modèle d'embeddings par défaut.")
    if kind != DefaultKind.EMBEDDING and model.category == ModelCategory.EMBEDDING:
        raise ValueError("Un modèle d'embeddings ne peut pas servir pour le chat.")
    if not model.is_enabled:
        raise ValueError("Active d'abord ce modèle.")

    field = _DEFAULT_FIELD[kind]
    await db.execute(update(LLMModel).where(LLMModel.id != model.id).values({field: False}))
    setattr(model, field, True)
