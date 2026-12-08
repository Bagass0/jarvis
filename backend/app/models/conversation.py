from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, false, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

DEFAULT_CONVERSATION_TITLE = "Nouvelle conversation"
# Une réponse en cours est réenregistrée chaque seconde ; sans nouvelle depuis ce délai
# (serveur redémarré pendant la génération), elle est considérée comme terminée.
GENERATION_STALE = timedelta(seconds=30)


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default=DEFAULT_CONVERSATION_TITLE)
    # Dernier modèle utilisé dans la conversation (NULL si le modèle a été supprimé)
    model_id: Mapped[int | None] = mapped_column(
        ForeignKey("llm_models.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Épinglée en haut de la liste (NULL = non épinglée) ; les dernières épinglées d'abord
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(TimestampMixin, Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MessageRole] = mapped_column(
        Enum(MessageRole, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])
    )
    content: Mapped[str] = mapped_column(Text)
    # Raisonnement du modèle (modèles "thinking"), affiché à part dans l'interface
    thinking: Mapped[str | None] = mapped_column(Text)
    # Tag du modèle ayant produit la réponse (conservé même si le modèle est supprimé)
    model_tag: Mapped[str | None] = mapped_column(String(200))
    # Sources citées (passages des dossiers, pièces jointes) : [{"n", "document_id", "name", …}]
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    # Fichiers fabriqués par l'outil create_file : [{"format", "title", "content", "style"}]
    # (mis en page au téléchargement)
    files: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    # Réponse en cours d'écriture : dernière sauvegarde (NULL = terminée)
    generating_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # « Stop » demandé (lu par la génération, quel que soit le processus qui la porte)
    stop_requested: Mapped[bool] = mapped_column(default=False, server_default=false())

    @property
    def generating(self) -> bool:
        return self.generating_at is not None and datetime.now(UTC) - self.generating_at < GENERATION_STALE
