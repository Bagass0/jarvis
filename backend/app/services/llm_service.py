"""Logique métier autour des modèles : choix du modèle, réglages, modèles par défaut."""

import asyncio
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.provider import ModelInfo, ProviderError
from app.llm.registry import get_llm_provider
from app.models.llm import LLMModel, ModelCategory, Provider
from app.schemas.llm import DefaultKind, ModelParams
from app.services.catalog import load_catalog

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
    """Modèle demandé, sinon « Rapide » (modèle par défaut), sinon « Fort », sinon le premier disponible."""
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
                LLMModel.is_default_fast.desc(),
                LLMModel.is_default_strong.desc(),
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
    # `think` n'est transmis qu'aux modèles qui savent raisonner (leur modèle de conversation l'attend)
    think = params.think if "thinking" in (model.capabilities or []) else None
    return {"options": options, "think": think}


InstalledMap = dict[int, set[str] | None]  # provider_id -> modèles servis (None = injoignable)


async def installed_by_provider(providers: Iterable[Provider]) -> InstalledMap:
    """Modèles servis par chaque serveur, interrogés en parallèle."""

    async def fetch(provider: Provider) -> tuple[int, set[str] | None]:
        try:
            installed = await get_llm_provider(provider).list_installed()
        except ProviderError:
            return provider.id, None
        return provider.id, {m.tag for m in installed}

    unique = {p.id: p for p in providers}.values()
    return dict(await asyncio.gather(*(fetch(p) for p in unique)))


def apply_model_info(model: LLMModel, info: ModelInfo) -> None:
    """Informations lues sur le serveur : taille du contexte (les capacités viennent du catalogue,
    vLLM ne les donne pas)."""
    if info.capabilities:
        model.capabilities = info.capabilities
    model.context_length = info.context_length


async def ensure_model_info(model: LLMModel) -> bool:
    """Complète les capacités d'un modèle déclaré sans elles (ex. : ajouté à la main) depuis le
    catalogue. Sans elles, `think` n'est pas transmis et un modèle réglé sans réflexion réfléchirait quand
    même. Retourne True si le modèle a été complété (l'appelant fait le commit)."""
    if model.capabilities:
        return False
    entry = next((e for e in load_catalog() if e.tag == model.tag), None)
    if entry is None or not entry.capabilities:
        return False
    model.capabilities = entry.capabilities
    return True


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
