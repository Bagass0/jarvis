"""Registre des serveurs LLM et des modèles, géré depuis l'interface superAdmin."""

from enum import StrEnum
from typing import Any

from sqlalchemy import Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


def _enum(enum_cls: type[StrEnum]) -> Enum:
    return Enum(enum_cls, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])


class ProviderKind(StrEnum):
    """Type de serveur. Pour ajouter MLX, LM Studio… : nouvelle valeur + nouvelle implémentation."""

    OLLAMA = "ollama"


class ModelCategory(StrEnum):
    CHAT = "chat"
    CODE = "code"
    VISION = "vision"
    EMBEDDING = "embedding"


class Provider(TimestampMixin, Base):
    """Un serveur d'inférence (ex : Ollama sur le Mac, Ollama sur un serveur GPU)."""

    __tablename__ = "llm_providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[ProviderKind] = mapped_column(_enum(ProviderKind), default=ProviderKind.OLLAMA)
    base_url: Mapped[str] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(default=True)


class LLMModel(TimestampMixin, Base):
    """Un modèle déclaré dans Jarvis, rattaché à un serveur."""

    __tablename__ = "llm_models"
    __table_args__ = (UniqueConstraint("provider_id", "tag", name="uq_llm_models_provider_tag"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(
        ForeignKey("llm_providers.id", ondelete="RESTRICT"), index=True
    )
    tag: Mapped[str] = mapped_column(String(200))  # ex : "qwen3.5:9b"
    display_name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[ModelCategory] = mapped_column(_enum(ModelCategory), default=ModelCategory.CHAT)

    # Détectés automatiquement via Ollama (`/api/show`) : vision, tools, thinking, embedding…
    capabilities: Mapped[list[str]] = mapped_column(JSONB, default=list)
    context_length: Mapped[int | None]

    # Réglages d'inférence : temperature, top_p, num_ctx, keep_alive, think
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    is_enabled: Mapped[bool] = mapped_column(default=True)
    is_default_strong: Mapped[bool] = mapped_column(default=False)
    is_default_fast: Mapped[bool] = mapped_column(default=False)
    is_default_embedding: Mapped[bool] = mapped_column(default=False)

    # Toujours chargé avec le modèle (jointure), pour savoir à quel serveur parler.
    provider: Mapped[Provider] = relationship(lazy="joined")
