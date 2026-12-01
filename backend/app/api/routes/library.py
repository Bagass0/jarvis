"""Base de connaissances (RAG) et accès aux fichiers des documents.

Tout utilisateur peut consulter la base, y ajouter des documents et interroger ; un document ne
peut être supprimé que par la personne qui l'a ajouté ou par un admin. Les documents synchronisés
depuis un NAS sont gérés par leur source (voir `sources.py`).
"""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, select

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.models.conversation import Conversation
from app.models.knowledge import Document, DocumentScope, DocumentStatus
from app.models.user import User, UserRole
from app.schemas.knowledge import (
    DocumentOut,
    FolderIn,
    LibraryStatsOut,
    ReindexIn,
    SearchHitOut,
    SearchIn,
    SkippedOut,
    UploadResultOut,
)
from app.services import knowledge

router = APIRouter(prefix="/library", tags=["base de connaissances"])
files_router = APIRouter(prefix="/documents", tags=["base de connaissances"])


def _can_edit(user: User, document: Document) -> bool:
    return user.has_role(UserRole.ADMIN) or document.uploaded_by == user.id


async def _library_document(db: DbSession, document_id: int) -> Document:
    document = await db.get(Document, document_id)
    if document is None or document.scope != DocumentScope.LIBRARY:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document introuvable.")
    return document


def report_out(report: knowledge.UploadReport) -> UploadResultOut:
    return UploadResultOut(
        added=[DocumentOut.model_validate(d) for d in report.added],
        duplicates=report.duplicates,
        skipped=[SkippedOut(**s) for s in report.skipped],
    )


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(db: DbSession, _: CurrentUser) -> list[Document]:
    return list(
        (
            await db.scalars(
                select(Document).where(Document.scope == DocumentScope.LIBRARY).order_by(Document.path)
            )
        ).all()
    )


@router.get("/stats", response_model=LibraryStatsOut)
async def stats(db: DbSession, _: CurrentUser) -> LibraryStatsOut:
    return LibraryStatsOut(**await knowledge.library_stats(db))


@router.post("/documents", response_model=UploadResultOut)
async def upload(
    db: DbSession,
    user: CurrentUser,
    files: Annotated[list[UploadFile], File()],
    paths: Annotated[list[str], Form()] = [],  # noqa: B006 - chemins relatifs (envoi de dossiers)
    modified: Annotated[list[str], Form()] = [],  # noqa: B006 - dates de modification (ms)
    folder: Annotated[str, Form()] = "",  # dossier de destination dans la base
) -> UploadResultOut:
    """Ajoute des fichiers (ou le contenu de dossiers) ; l'indexation se fait en arrière-plan."""
    report = await knowledge.add_uploads(
        db, files, paths, modified, scope=DocumentScope.LIBRARY, user_id=user.id, folder=folder
    )
    await db.commit()
    return report_out(report)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: int, db: DbSession, user: CurrentUser) -> Response:
    document = await _library_document(db, document_id)
    if document.source_id is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ce document est synchronisé depuis un NAS : supprime-le sur le NAS, ou retire son dossier de la synchronisation.",
        )
    if not _can_edit(user, document):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur de l'ajout ou un admin peut le supprimer.")
    key = document.storage_key
    await db.delete(document)
    await db.commit()
    await knowledge.delete_files_if_unused(db, {key})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/folders/delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete_folder(payload: FolderIn, db: DbSession, _: AdminUser) -> Response:
    """Supprime tous les documents d'un dossier (et de ses sous-dossiers), sauf ceux synchronisés
    depuis un NAS (gérés par leur source)."""
    prefix = payload.path.strip("/")
    documents = (
        await db.scalars(
            select(Document).where(
                Document.scope == DocumentScope.LIBRARY,
                Document.source_id.is_(None),
                or_(Document.path == prefix, Document.path.startswith(prefix + "/")),
            )
        )
    ).all()
    keys = {d.storage_key for d in documents}
    for document in documents:
        await db.delete(document)
    await db.commit()
    await knowledge.delete_files_if_unused(db, keys)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut)
async def reindex_document(document_id: int, db: DbSession, user: CurrentUser) -> Document:
    document = await _library_document(db, document_id)
    if not _can_edit(user, document):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur de l'ajout ou un admin peut le réindexer.")
    document.status, document.error = DocumentStatus.QUEUED, None
    knowledge.enqueue_index(db, document)
    await db.commit()
    return document


@router.post("/reindex")
async def reindex_all(payload: ReindexIn, db: DbSession, _: AdminUser) -> dict[str, int]:
    """Réindexe la base : après un changement de modèle d'embeddings, ou pour réessayer les erreurs."""
    query = select(Document).where(Document.scope == DocumentScope.LIBRARY)
    if payload.only_outdated:
        model, _provider = await knowledge.embedding_model(db)
        query = query.where(
            or_(
                Document.status == DocumentStatus.ERROR,
                Document.embedding_model.is_(None),
                Document.embedding_model != model.tag,
            ),
            Document.status != DocumentStatus.QUEUED,
        )
    documents = (await db.scalars(query)).all()
    for document in documents:
        document.status, document.error = DocumentStatus.QUEUED, None
        knowledge.enqueue_index(db, document)
    await db.commit()
    return {"queued": len(documents)}


@router.post("/search", response_model=list[SearchHitOut])
async def search(payload: SearchIn, db: DbSession, _: CurrentUser) -> list[SearchHitOut]:
    """Teste la recherche : quels passages Jarvis trouverait-il pour cette question ?"""
    try:
        hits = await knowledge.search(db, payload.query, library=True, limit=payload.limit)
    except knowledge.KnowledgeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return [
        SearchHitOut(
            document_id=h.document_id, filename=h.filename, path=h.path, location=h.location,
            content=h.content, score=round(h.score, 4),
            similarity=None if h.similarity is None else round(h.similarity, 3), keyword=h.keyword,
        )
        for h in hits
    ]


@files_router.get("/{document_id}/file")
async def download(document_id: int, db: DbSession, user: CurrentUser) -> FileResponse:
    """Ouvre le fichier d'origine (lien des sources citées)."""
    document = await db.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document introuvable.")
    if document.scope == DocumentScope.CONVERSATION:
        conversation = await db.get(Conversation, document.conversation_id)
        if conversation is None or conversation.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Document introuvable.")
    path = knowledge.storage_path(document.storage_key)
    if not path.exists():
        raise HTTPException(status.HTTP_410_GONE, "Le fichier n'est plus disponible sur le serveur.")
    return FileResponse(
        path,
        filename=knowledge.safe_filename(document.filename),
        content_disposition_type="inline",
    )
