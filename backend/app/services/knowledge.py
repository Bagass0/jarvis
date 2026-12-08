"""Base de connaissances (RAG) : stockage, indexation, recherche hybride et contexte du chat."""

import asyncio
import hashlib
import logging
import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from fastapi import UploadFile
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.llm.provider import LLMProvider, ProviderError
from app.llm.registry import get_llm_provider
from app.models.job import Job, JobKind, JobStatus
from app.models.knowledge import Document, DocumentChunk, DocumentScope, DocumentStatus
from app.models.llm import LLMModel
from app.services.chunking import chunk_context, chunk_sections
from app.services.extraction import ExtractionError, extract, unsupported_reason

logger = logging.getLogger("jarvis.knowledge")

EMBED_BATCH = 16
PRIORITY_ATTACHMENT = 10  # une pièce jointe du chat passe avant un import de milliers de fichiers
PRIORITY_LIBRARY = 0
PRIORITY_SYNC = -1  # synchronisation NAS : après les envois manuels
SEARCH_CANDIDATES = 40  # candidats par méthode (sens / mots-clés) avant fusion
MIN_SIMILARITY = 0.25  # en dessous, un passage trouvé uniquement « par le sens » est écarté
MAX_CHUNKS_PER_DOCUMENT = 2
# La base est consultée à chaque question, mais ses passages ne sont donnés au modèle que si le
# meilleur est assez proche de la question (sinon : question sans rapport, réponse plus rapide).
# Mesuré sur la base réelle : vraies questions ≥ 0,56 ; « écris un script », « c'est quoi un LLM »…
# ≤ 0,49. Prudent : dans le doute, les documents sont donnés.
LIBRARY_RELEVANCE = 0.5
CHARS_PER_TOKEN = 4  # approximation pour le français
SKIPPED_NAMES = (".", "~$")  # fichiers cachés, fichiers temporaires d'Office


class KnowledgeError(Exception):
    """Erreur lisible (modèle d'embeddings absent, serveur injoignable…)."""


# ---------------------------------------------------------------- stockage des fichiers
def documents_dir() -> Path:
    path = Path(get_settings().documents_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def storage_path(storage_key: str) -> Path:
    return documents_dir() / storage_key


def clean_relative_path(raw: str | None, filename: str) -> str:
    """Chemin relatif sûr : pas de « .. », pas de chemin absolu, séparateurs normalisés."""
    raw = (raw or filename).replace("\\", "/")
    parts = [p.strip() for p in raw.split("/") if p.strip() and p.strip() not in (".", "..")]
    return "/".join(parts)[-1000:] or filename


def is_skipped(filename: str) -> bool:
    return filename.startswith(SKIPPED_NAMES) or filename in ("Thumbs.db", "desktop.ini")


@dataclass
class StoredFile:
    sha256: str
    size: int
    storage_key: str


def store_stream(read: Callable[[int], bytes], extension: str) -> StoredFile:
    """Version synchrone de `store_upload` (lecture depuis un NAS, dans un thread)."""
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    base = documents_dir()
    temp = base / f".sync-{os.getpid()}-{threading.get_ident()}"
    digest = hashlib.sha256()
    size = 0
    try:
        with temp.open("wb") as out:
            while chunk := read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise KnowledgeError(f"Fichier trop volumineux (maximum {get_settings().max_upload_mb} Mo).")
                digest.update(chunk)
                out.write(chunk)
        sha = digest.hexdigest()
        key = f"{sha[:2]}/{sha}{extension}"
        final = base / key
        final.parent.mkdir(parents=True, exist_ok=True)
        if final.exists():
            temp.unlink()
        else:
            temp.replace(final)
        return StoredFile(sha, size, key)
    finally:
        if temp.exists():
            temp.unlink()


async def store_upload(upload: UploadFile, extension: str) -> StoredFile:
    """Copie le fichier envoyé dans DOCUMENTS_DIR, sous son empreinte SHA-256 (dédoublonnage)."""
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    base = documents_dir()
    temp = base / f".upload-{os.getpid()}-{id(upload)}"
    digest = hashlib.sha256()
    size = 0
    try:
        with temp.open("wb") as out:
            while chunk := await upload.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise KnowledgeError(f"Fichier trop volumineux (maximum {get_settings().max_upload_mb} Mo).")
                digest.update(chunk)
                out.write(chunk)
        sha = digest.hexdigest()
        key = f"{sha[:2]}/{sha}{extension}"
        final = base / key
        final.parent.mkdir(parents=True, exist_ok=True)
        if final.exists():
            temp.unlink()
        else:
            temp.replace(final)
        return StoredFile(sha, size, key)
    finally:
        if temp.exists():
            temp.unlink()


async def delete_files_if_unused(db: AsyncSession, storage_keys: set[str]) -> None:
    """Supprime du disque les fichiers qui ne sont plus utilisés par aucun document."""
    if not storage_keys:
        return
    used = set(
        (await db.scalars(select(Document.storage_key).where(Document.storage_key.in_(storage_keys)))).all()
    )
    for key in storage_keys - used:
        try:
            storage_path(key).unlink(missing_ok=True)
        except OSError:
            logger.warning("Impossible de supprimer le fichier %s", key)


# ---------------------------------------------------------------- ajout de documents
@dataclass
class UploadReport:
    added: list[Document] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)  # {path, reason}


async def add_uploads(
    db: AsyncSession,
    uploads: list[UploadFile],
    paths: list[str],
    modified: list[str],
    *,
    scope: DocumentScope,
    user_id: int,
    conversation_id: int | None = None,
    folder: str = "",
) -> UploadReport:
    """Enregistre les fichiers envoyés et programme leur indexation. L'appelant fait le commit."""
    report = UploadReport()
    for i, upload in enumerate(uploads):
        filename = PurePosixPath((upload.filename or "fichier").replace("\\", "/")).name
        relative = clean_relative_path(paths[i] if i < len(paths) else None, filename)
        if folder:
            relative = clean_relative_path(f"{folder}/{relative}", filename)
        extension = PurePosixPath(filename).suffix.lower()
        if is_skipped(filename):
            continue
        if reason := unsupported_reason(extension):
            report.skipped.append({"path": relative, "reason": reason})
            continue
        try:
            stored = await store_upload(upload, extension)
        except KnowledgeError as exc:
            report.skipped.append({"path": relative, "reason": str(exc)})
            continue

        duplicate = select(Document.id).where(Document.sha256 == stored.sha256, Document.scope == scope)
        if conversation_id is not None:
            duplicate = duplicate.where(Document.conversation_id == conversation_id)
        if await db.scalar(duplicate.limit(1)):
            report.duplicates.append(relative)
            continue

        modified_at = None
        if i < len(modified) and modified[i].isdigit():
            modified_at = datetime.fromtimestamp(int(modified[i]) / 1000, tz=UTC)
        document = Document(
            scope=scope,
            conversation_id=conversation_id,
            uploaded_by=user_id,
            path=relative,
            filename=filename[:300],
            extension=extension,
            size_bytes=stored.size,
            sha256=stored.sha256,
            storage_key=stored.storage_key,
            file_modified_at=modified_at,
            status=DocumentStatus.QUEUED,
        )
        db.add(document)
        await db.flush()
        enqueue_index(db, document)
        report.added.append(document)
    return report


def enqueue_index(db: AsyncSession, document: Document) -> None:
    db.add(Job(
        kind=JobKind.INDEX_DOCUMENT,
        payload={"document_id": document.id},
        status=JobStatus.QUEUED,
        priority=(
            PRIORITY_ATTACHMENT
            if document.scope == DocumentScope.CONVERSATION
            else PRIORITY_SYNC if document.source_id is not None else PRIORITY_LIBRARY
        ),
        progress={},
    ))


# ---------------------------------------------------------------- modèle d'embeddings
async def embedding_model(db: AsyncSession) -> tuple[LLMModel, LLMProvider]:
    model = await db.scalar(
        select(LLMModel).where(LLMModel.is_default_embedding.is_(True), LLMModel.is_enabled.is_(True))
    )
    if model is None:
        raise KnowledgeError(
            "Aucun modèle d'embeddings par défaut : choisis-en un dans Administration › Modèles."
        )
    return model, get_llm_provider(model.provider)


QUERY_INSTRUCTION = (
    "Instruct: Given a question, retrieve passages from the organization's internal documents "
    "(quotes, contracts, suppliers, procedures, reports, spreadsheets) that answer it\nQuery: "
)


def query_text_for(model_tag: str, question: str) -> str:
    """Les modèles Qwen3-Embedding cherchent mieux avec une consigne devant la question."""
    return QUERY_INSTRUCTION + question if "qwen3-embedding" in model_tag else question


async def embed(provider: LLMProvider, model: LLMModel, texts: list[str]) -> list[list[float]]:
    try:
        return await provider.embed(model.tag, texts)
    except ProviderError as exc:
        raise KnowledgeError(f"Vectorisation impossible : {exc}") from exc


# ---------------------------------------------------------------- indexation (worker)
async def index_document(document_id: int) -> None:
    """Lit le fichier, le découpe, vectorise les passages et les enregistre."""
    async with SessionLocal() as db:
        document = await db.get(Document, document_id)
        if document is None:
            return  # supprimé entre-temps
        document.status = DocumentStatus.PROCESSING
        document.error = None
        await db.commit()
        try:
            model, provider = await embedding_model(db)
        except KnowledgeError as exc:
            document.status, document.error = DocumentStatus.ERROR, str(exc)
            await db.commit()
            return
        model_tag = model.tag
        path, extension, relative = storage_path(document.storage_key), document.extension, document.path

    async def fail(status: DocumentStatus, message: str) -> None:
        async with SessionLocal() as db:
            await db.execute(
                update(Document).where(Document.id == document_id).values(status=status, error=message)
            )
            await db.commit()

    try:
        extracted = await asyncio.to_thread(extract, path, extension)
    except ExtractionError as exc:
        await fail(DocumentStatus.ERROR, str(exc))
        return
    full_text = extracted.text
    if len(full_text.strip()) < 20:
        await fail(
            DocumentStatus.EMPTY,
            "Aucun texte lisible : document scanné ou composé d'images (la lecture OCR n'est pas encore disponible).",
        )
        return

    chunks = chunk_sections(extracted.sections)
    contexts = [chunk_context(relative, c.location) for c in chunks]
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = [f"{contexts[i]}\n{chunks[i].content}" for i in range(start, min(start + EMBED_BATCH, len(chunks)))]
        try:
            vectors += await embed(provider, model, batch)
        except KnowledgeError as exc:
            await fail(DocumentStatus.ERROR, str(exc))
            raise

    async with SessionLocal() as db:
        document = await db.get(Document, document_id)
        if document is None:
            return
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        db.add_all(
            DocumentChunk(
                document_id=document_id,
                position=i,
                location=chunk.location[:200],
                context=contexts[i],
                content=chunk.content,
                embedding=vectors[i],
                embedding_model=model_tag,
            )
            for i, chunk in enumerate(chunks)
        )
        document.text = full_text
        document.char_count = len(full_text)
        document.page_count = extracted.page_count
        document.chunk_count = len(chunks)
        document.embedding_model = model_tag
        document.status = DocumentStatus.READY
        document.indexed_at = datetime.now(UTC)
        await db.commit()
    logger.info("✔ indexé : %s (%d passages)", relative, len(chunks))


# ---------------------------------------------------------------- recherche hybride
_SEARCH_SQL = text("""
WITH q AS (
    SELECT CAST(CAST(:qvec AS text) AS vector) AS v,
           replace(plainto_tsquery('french', f_unaccent(:qtext))::text, ' & ', ' | ') AS t
),
scoped AS (
    SELECT c.id
    FROM document_chunks c JOIN documents d ON d.id = c.document_id
    WHERE d.status = 'ready' AND c.embedding_model = :model
      AND ((:library AND d.scope = 'library') OR (d.conversation_id = :conversation_id AND :attachments))
),
vec AS (
    SELECT c.id, 1 - (c.embedding <=> q.v) AS sim,
           row_number() OVER (ORDER BY c.embedding <=> q.v) AS r
    FROM document_chunks c, q
    WHERE c.id IN (SELECT id FROM scoped)
    ORDER BY c.embedding <=> q.v
    LIMIT :candidates
),
kw AS (
    SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.search, q.t::tsquery) DESC) AS r
    FROM document_chunks c, q
    WHERE q.t <> '' AND c.id IN (SELECT id FROM scoped) AND c.search @@ q.t::tsquery
    ORDER BY ts_rank_cd(c.search, q.t::tsquery) DESC
    LIMIT :candidates
)
SELECT id, sum(score) AS score, max(sim) AS sim, bool_or(keyword) AS keyword
FROM (
    SELECT id, 1.0 / (60 + r) AS score, sim, false AS keyword FROM vec
    UNION ALL
    SELECT id, 1.0 / (60 + r) AS score, NULL, true AS keyword FROM kw
) fused
GROUP BY id
ORDER BY score DESC
LIMIT :limit
""")


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    scope: DocumentScope
    filename: str
    path: str
    location: str
    context: str
    content: str
    score: float
    similarity: float | None
    keyword: bool
    file_modified_at: datetime | None


async def search(
    db: AsyncSession,
    question: str,
    *,
    library: bool = True,
    conversation_id: int | None = None,
    limit: int = 8,
    max_chars: int | None = None,
) -> list[Hit]:
    """Recherche hybride : par le sens (vecteurs) ET par mots-clés (plein texte), fusionnées (RRF).

    Les mots-clés rattrapent ce que le sens rate souvent : noms propres, villes, chiffres.
    """
    model, provider = await embedding_model(db)
    vector = (await embed(provider, model, [query_text_for(model.tag, question)]))[0]
    rows = (
        await db.execute(
            _SEARCH_SQL,
            {
                "qvec": "[" + ",".join(f"{x:.7g}" for x in vector) + "]",
                "qtext": question,
                "model": model.tag,
                "library": library,
                "conversation_id": conversation_id,
                "attachments": conversation_id is not None,
                "candidates": SEARCH_CANDIDATES,
                "limit": limit * 4,
            },
        )
    ).all()
    if not rows:
        return []
    ranked = {row.id: row for row in rows}
    details = (
        await db.execute(
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(ranked))
        )
    ).all()
    by_id = {chunk.id: (chunk, document) for chunk, document in details}

    hits: list[Hit] = []
    per_document: dict[int, int] = {}
    seen_contents: set[str] = set()
    used_chars = 0
    for row in rows:  # déjà triés par score
        if row.id not in by_id:
            continue
        if not row.keyword and (row.sim is None or row.sim < MIN_SIMILARITY):
            continue  # trouvé seulement « par le sens » et trop éloigné : bruit probable
        chunk, document = by_id[row.id]
        if per_document.get(document.id, 0) >= MAX_CHUNKS_PER_DOCUMENT:
            continue  # diversité : pas tout le même document
        if chunk.content in seen_contents:
            continue  # copie du même fichier dans un autre dossier (fréquent sur un NAS)
        seen_contents.add(chunk.content)
        if max_chars is not None and used_chars + len(chunk.content) > max_chars and hits:
            break
        per_document[document.id] = per_document.get(document.id, 0) + 1
        used_chars += len(chunk.content)
        hits.append(Hit(
            chunk_id=chunk.id,
            document_id=document.id,
            scope=document.scope,
            filename=document.filename,
            path=document.path,
            location=chunk.location,
            context=chunk.context,
            content=chunk.content,
            score=float(row.score),
            similarity=None if row.sim is None else float(row.sim),
            keyword=bool(row.keyword),
            file_modified_at=document.file_modified_at,
        ))
        if len(hits) >= limit:
            break
    return hits


# ---------------------------------------------------------------- contexte du chat
CONTEXT_INSTRUCTIONS = (
    "Voici des extraits de documents (base de connaissances de l'agence, pièces jointes) trouvés "
    "automatiquement pour cette question ; ils peuvent être hors sujet.\n"
    "- S'ils aident à répondre, appuie-toi dessus et cite-les avec leur numéro entre crochets, par "
    "exemple [2].\n"
    "- S'ils sont hors sujet (question générale, explication d'un concept, rédaction, fichier demandé "
    "sur un thème…), ignore-les complètement : n'en parle pas, ne les cite pas, réponds avec tes "
    "connaissances.\n"
    "- Pour une question sur l'agence, ses clients ou ses dossiers, n'invente jamais un nom, un prix, une "
    "date ou un contact absent des documents : dis que l'information n'y figure pas.\n"
    "- Les documents peuvent être anciens : précise l'année ou la date quand c'est utile (un ancien "
    "devis n'est peut-être plus à jour)."
)


@dataclass
class ChatContext:
    text: str | None = None  # message système à insérer avant la question
    sources: list[dict[str, Any]] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


def _source(n: int, document: Document | Hit, location: str = "") -> dict[str, Any]:
    return {
        "n": n,
        "document_id": document.document_id if isinstance(document, Hit) else document.id,
        "name": document.filename,
        "path": document.path,
        "location": location,
        "scope": str(document.scope),
    }


def relevant_hits(hits: list[Hit]) -> list[Hit]:
    """Écarte les passages de la base si aucun n'est vraiment proche de la question.

    Les pièces jointes sont toujours gardées : l'utilisateur les a données exprès.
    """
    best = max((h.similarity or 0 for h in hits if h.scope == DocumentScope.LIBRARY), default=0)
    if best >= LIBRARY_RELEVANCE:
        return hits
    return [h for h in hits if h.scope != DocumentScope.LIBRARY]


def _date_hint(moment: datetime | None) -> str:
    return f" · fichier daté du {moment:%d/%m/%Y}" if moment else ""


async def build_chat_context(
    db: AsyncSession,
    *,
    conversation_id: int,
    question: str,
    previous_question: str | None,
    use_library: bool,
    num_ctx: int,
    library_share: float = 0.35,
) -> ChatContext:
    """Prépare ce que le modèle doit lire : pièces jointes (entières si possible) + passages trouvés.

    Budget : ~40 % du contexte du modèle pour les pièces jointes entières, ~35 % pour les passages
    (moins quand Internet est aussi consulté : `library_share`).
    """
    result = ChatContext()
    attachments = (
        await db.scalars(
            select(Document)
            .where(Document.conversation_id == conversation_id)
            .order_by(Document.char_count, Document.id)
        )
    ).all()

    pending = [d for d in attachments if d.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING)]
    if pending:
        result.notices.append(
            f"{len(pending)} pièce(s) jointe(s) encore en cours de lecture, pas encore prise(s) en compte."
        )
    unreadable = [d for d in attachments if d.status in (DocumentStatus.EMPTY, DocumentStatus.ERROR)]
    for d in unreadable:
        result.notices.append(f"« {d.filename} » n'a pas pu être lu : {d.error or 'aucun texte'}.")

    blocks: list[str] = []
    budget = int(num_ctx * 0.40 * CHARS_PER_TOKEN)
    large: list[Document] = []
    for document in (d for d in attachments if d.status == DocumentStatus.READY):
        if document.text and len(document.text) <= budget:
            budget -= len(document.text)
            n = len(result.sources) + 1
            result.sources.append(_source(n, document))
            blocks.append(f"[{n}] Pièce jointe : {document.filename}\n{document.text}")
        else:
            large.append(document)
    if large:
        result.notices.append(
            "Pièce(s) jointe(s) trop longue(s) pour être lue(s) en entier ("
            + ", ".join(d.filename for d in large)
            + ") : seuls les passages utiles à ta question sont utilisés."
        )

    if use_library or large:
        query = question
        if previous_question and len(question.split()) < 8:
            query = f"{previous_question}\n{question}"  # question de suite : « et à Bordeaux ? »
        try:
            hits = await search(
                db,
                query,
                library=use_library,
                conversation_id=conversation_id if large else None,
                limit=8,
                max_chars=int(num_ctx * library_share * CHARS_PER_TOKEN),
            )
        except KnowledgeError as exc:
            result.notices.append(f"Recherche dans les documents indisponible : {exc}")
            hits = []
        for hit in relevant_hits(hits):
            n = len(result.sources) + 1
            result.sources.append(_source(n, hit, hit.location))
            label = "Pièce jointe" if hit.scope == DocumentScope.CONVERSATION else "Base de connaissances"
            blocks.append(f"[{n}] {label} · {hit.context}{_date_hint(hit.file_modified_at)}\n{hit.content}")

    if blocks:
        result.text = CONTEXT_INSTRUCTIONS + "\n\n" + "\n\n".join(blocks)
    return result


# ---------------------------------------------------------------- statistiques
async def library_stats(db: AsyncSession) -> dict[str, Any]:
    by_status = dict(
        (
            await db.execute(
                select(Document.status, func.count())
                .where(Document.scope == DocumentScope.LIBRARY)
                .group_by(Document.status)
            )
        ).all()
    )
    totals = (
        await db.execute(
            select(func.count(), func.coalesce(func.sum(Document.size_bytes), 0), func.coalesce(func.sum(Document.chunk_count), 0))
            .where(Document.scope == DocumentScope.LIBRARY)
        )
    ).one()
    try:
        model, _ = await embedding_model(db)
        model_tag: str | None = model.tag
    except KnowledgeError:
        model_tag = None
    outdated = 0
    if model_tag:
        outdated = await db.scalar(
            select(func.count()).where(
                Document.scope == DocumentScope.LIBRARY,
                Document.status == DocumentStatus.READY,
                Document.embedding_model != model_tag,
            )
        ) or 0
    return {
        "documents": totals[0],
        "size_bytes": int(totals[1]),
        "chunks": int(totals[2]),
        "ready": by_status.get(DocumentStatus.READY, 0),
        "pending": by_status.get(DocumentStatus.QUEUED, 0) + by_status.get(DocumentStatus.PROCESSING, 0),
        "empty": by_status.get(DocumentStatus.EMPTY, 0),
        "errors": by_status.get(DocumentStatus.ERROR, 0),
        "embedding_model": model_tag,
        "outdated": outdated,
    }


def safe_filename(name: str) -> str:
    return re.sub(r'[\r\n"]', "_", name)
