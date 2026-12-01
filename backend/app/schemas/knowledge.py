from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.knowledge import DocumentStatus


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    path: str
    filename: str
    extension: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    page_count: int | None
    chunk_count: int
    char_count: int
    uploaded_by: int | None
    file_modified_at: datetime | None
    created_at: datetime
    indexed_at: datetime | None
    source_id: int | None  # synchronisé depuis un NAS (géré par la synchronisation)


class SkippedOut(BaseModel):
    path: str
    reason: str


class UploadResultOut(BaseModel):
    added: list[DocumentOut]
    duplicates: list[str]  # déjà présents (même contenu)
    skipped: list[SkippedOut]  # format non pris en charge, trop volumineux…


class LibraryStatsOut(BaseModel):
    documents: int
    size_bytes: int
    chunks: int
    ready: int
    pending: int  # en attente ou en cours d'indexation
    empty: int  # sans texte lisible (scans)
    errors: int
    embedding_model: str | None
    outdated: int  # indexés avec un autre modèle d'embeddings : à réindexer


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(8, ge=1, le=30)


class SearchHitOut(BaseModel):
    document_id: int
    filename: str
    path: str
    location: str
    content: str
    score: float
    similarity: float | None
    keyword: bool


class FolderIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class ReindexIn(BaseModel):
    only_outdated: bool = True  # seulement les documents indexés avec un autre modèle (ou en erreur)


# ---------------------------------------------------------------- sources synchronisées (NAS)
class SyncSourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)  # dossier racine dans la base
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(445, ge=1, le=65535)
    share: str = Field(min_length=1, max_length=255)
    username: str = Field(min_length=1, max_length=255)
    password: str | None = Field(None, max_length=255)  # vide en modification = inchangé
    domain: str = Field("", max_length=255)
    folders: list[str] = Field(default_factory=list, max_length=200)  # vide = tout le partage
    interval_minutes: int = Field(60, ge=15, le=10080)
    enabled: bool = True


class SyncJobOut(BaseModel):
    id: int
    status: str
    progress: dict[str, Any]


class SyncSourceOut(BaseModel):
    id: int
    name: str
    host: str
    port: int
    share: str
    username: str
    domain: str
    folders: list[str]
    interval_minutes: int
    enabled: bool
    last_sync_at: datetime | None
    last_status: str | None
    last_error: str | None
    last_stats: dict[str, Any]
    documents: int
    job: SyncJobOut | None  # synchronisation en attente ou en cours


class BrowseIn(BaseModel):
    source_id: int | None = None  # modification d'une source : mot de passe enregistré si non ressaisi
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(445, ge=1, le=65535)
    share: str = Field(min_length=1, max_length=255)
    username: str = Field(min_length=1, max_length=255)
    password: str | None = Field(None, max_length=255)
    domain: str = Field("", max_length=255)
    path: str = Field("", max_length=1000)


class BrowseOut(BaseModel):
    path: str
    folders: list[str]
