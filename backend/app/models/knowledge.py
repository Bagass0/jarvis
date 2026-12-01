"""Base de connaissances (RAG) : documents envoyés et leurs passages indexés.

- scope « library »      : base de connaissances commune, interrogée depuis toutes les conversations ;
- scope « conversation » : pièce jointe d'une conversation, visible uniquement dans celle-ci.

Chaque document est découpé en passages (`document_chunks`) qui portent :
- un vecteur (`embedding`, pgvector) pour la recherche par le sens ;
- un index plein texte (`search`, français, sans accents) pour la recherche par mots-clés.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, Computed, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from app.db.base import Base, TimestampMixin, str_enum


class Vector(UserDefinedType):
    """Type `vector` de pgvector, sans dimension fixe (le modèle d'embeddings peut changer).

    Les valeurs sont envoyées sous forme de texte « [0.1,0.2,…] » puis converties par PostgreSQL :
    aucun pilote spécifique n'est nécessaire.
    """

    cache_ok = True

    def get_col_spec(self, **_: Any) -> str:
        return "vector"

    def bind_processor(self, dialect: Any):  # noqa: ANN201
        def process(value: list[float] | None) -> str | None:
            if value is None:
                return None
            return "[" + ",".join(f"{x:.7g}" for x in value) + "]"

        return process

    def bind_expression(self, bindvalue: Any) -> Any:
        from sqlalchemy import Text as _Text
        from sqlalchemy import cast

        return cast(cast(bindvalue, _Text), self)


class DocumentScope(StrEnum):
    LIBRARY = "library"
    CONVERSATION = "conversation"


class DocumentStatus(StrEnum):
    QUEUED = "queued"  # en attente d'indexation
    PROCESSING = "processing"
    READY = "ready"
    EMPTY = "empty"  # aucun texte lisible (ex. : PDF scanné)
    ERROR = "error"


class SyncSource(TimestampMixin, Base):
    """Dossier réseau (NAS, partage Windows) synchronisé automatiquement avec la base de connaissances.

    Jarvis le lit en SMB, en lecture seule : nouveaux fichiers indexés, fichiers modifiés réindexés,
    fichiers supprimés retirés de la base.
    """

    __tablename__ = "sync_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)  # dossier racine dans la base
    host: Mapped[str] = mapped_column(String(255))  # adresse IP (ou nom DNS) du NAS
    port: Mapped[int] = mapped_column(default=445)
    share: Mapped[str] = mapped_column(String(255))  # nom du partage, ex. « Documents »
    username: Mapped[str] = mapped_column(String(255))
    password_encrypted: Mapped[str] = mapped_column(Text)  # chiffré (clé dérivée de JWT_SECRET)
    domain: Mapped[str] = mapped_column(String(255), default="")
    folders: Mapped[list[str]] = mapped_column(JSONB, default=list)  # vide = tout le partage
    interval_minutes: Mapped[int] = mapped_column(default=60)
    enabled: Mapped[bool] = mapped_column(default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))  # ok | warning | error | running
    last_error: Mapped[str | None] = mapped_column(Text)
    last_stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Document(TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_scope_sha", "scope", "sha256"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[DocumentScope] = mapped_column(str_enum(DocumentScope), index=True)
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    path: Mapped[str] = mapped_column(String(1000))  # chemin relatif, ex. « 2025/Salon X/devis.pdf »
    filename: Mapped[str] = mapped_column(String(300))
    extension: Mapped[str] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(200))  # fichier dans DOCUMENTS_DIR
    file_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus), default=DocumentStatus.QUEUED, index=True
    )
    error: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)  # texte extrait complet
    char_count: Mapped[int] = mapped_column(default=0)
    page_count: Mapped[int | None]
    chunk_count: Mapped[int] = mapped_column(default=0)
    embedding_model: Mapped[str | None] = mapped_column(String(200))
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Documents synchronisés depuis un NAS : gérés par la synchronisation, pas à la main
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("sync_sources.id", ondelete="CASCADE"), index=True
    )
    source_path: Mapped[str | None] = mapped_column(String(1000))  # chemin dans le partage
    source_size: Mapped[int | None] = mapped_column(BigInteger)
    source_mtime: Mapped[float | None]  # date de modification sur le NAS (détection des changements)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    location: Mapped[str] = mapped_column(String(200), default="")  # « page 3 », « feuille X »…
    # Contexte (dossier, fichier, emplacement) : aide la recherche, notamment par mots-clés
    context: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(), deferred=True)
    embedding_model: Mapped[str | None] = mapped_column(String(200), index=True)
    search: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('french', f_unaccent(context || ' ' || content))", persisted=True),
        deferred=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


Index("ix_document_chunks_search", DocumentChunk.search, postgresql_using="gin")
