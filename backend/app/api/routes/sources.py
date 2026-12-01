"""Sources synchronisées (NAS, partages réseau) de la base de connaissances.

Tout le monde voit les sources et leur état ; seuls les admins les ajoutent, les modifient ou les
suppriment. Le mot de passe du NAS est chiffré en base et n'est jamais renvoyé.
"""

import asyncio

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.core.crypto import decrypt, encrypt
from app.models.job import ACTIVE_STATUSES, Job, JobKind, JobStatus
from app.models.knowledge import Document, SyncSource
from app.models.user import UserRole
from app.schemas.knowledge import BrowseIn, BrowseOut, SyncJobOut, SyncSourceIn, SyncSourceOut
from app.services import knowledge, sync

router = APIRouter(prefix="/library/sources", tags=["base de connaissances"])


def _clean_name(raw: str) -> str:
    name = raw.replace("/", "-").replace("\\", "-").strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Nom invalide.")
    return name


def _clean_folders(folders: list[str]) -> list[str]:
    cleaned = sorted({"/".join(p for p in f.replace("\\", "/").split("/") if p.strip() and p not in (".", "..")) for f in folders})
    cleaned = [f for f in cleaned if f]
    # « 2024 » et « 2024/Salon X » : le second est déjà inclus dans le premier
    return [f for f in cleaned if not any(f.startswith(other + "/") for other in cleaned if other != f)]


async def _get(db: DbSession, source_id: int) -> SyncSource:
    source = await db.get(SyncSource, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source introuvable.")
    return source


async def _out(db: DbSession, sources: list[SyncSource], *, full: bool) -> list[SyncSourceOut]:
    ids = [s.id for s in sources]
    counts = dict(
        (await db.execute(
            select(Document.source_id, func.count()).where(Document.source_id.in_(ids)).group_by(Document.source_id)
        )).all()
    )
    jobs: dict[int, Job] = {}
    for job in (await db.scalars(
        select(Job).where(Job.kind == JobKind.SYNC_SOURCE, Job.status.in_(ACTIVE_STATUSES)).order_by(Job.id)
    )).all():
        jobs.setdefault(int(job.payload.get("source_id", 0)), job)
    result = []
    for s in sources:
        job = jobs.get(s.id)
        result.append(SyncSourceOut(
            id=s.id, name=s.name,
            # Pour les non-admins : l'état de la synchronisation, pas les détails de connexion
            host=s.host if full else "", port=s.port, share=s.share if full else "",
            username=s.username if full else "", domain=s.domain if full else "",
            folders=list(s.folders or []), interval_minutes=s.interval_minutes, enabled=s.enabled,
            last_sync_at=s.last_sync_at, last_status=s.last_status, last_error=s.last_error,
            last_stats=s.last_stats or {}, documents=counts.get(s.id, 0),
            job=SyncJobOut(id=job.id, status=job.status, progress=job.progress or {}) if job else None,
        ))
    return result


@router.get("", response_model=list[SyncSourceOut])
async def list_sources(db: DbSession, user: CurrentUser) -> list[SyncSourceOut]:
    sources = list((await db.scalars(select(SyncSource).order_by(SyncSource.name))).all())
    return await _out(db, sources, full=user.has_role(UserRole.ADMIN))


@router.post("/browse", response_model=BrowseOut)
async def browse(payload: BrowseIn, db: DbSession, _: AdminUser) -> BrowseOut:
    """Teste la connexion et liste les sous-dossiers (choix des dossiers à synchroniser)."""
    password = payload.password
    if not password and payload.source_id is not None:
        password = decrypt((await _get(db, payload.source_id)).password_encrypted)
    if not password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Mot de passe requis.")
    conn = sync.Connection(payload.host.strip(), payload.share.strip().strip("/\\"), payload.username.strip(),
                           password, payload.domain.strip(), payload.port)
    path = "/".join(p for p in payload.path.replace("\\", "/").split("/") if p and p not in (".", ".."))
    try:
        folders = await asyncio.wait_for(asyncio.to_thread(sync.list_folders, conn, path), timeout=30)
    except sync.SyncError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, sync.explain(TimeoutError(), conn)) from exc
    return BrowseOut(path=path, folders=folders)


@router.post("", response_model=SyncSourceOut, status_code=status.HTTP_201_CREATED)
async def create_source(payload: SyncSourceIn, db: DbSession, user: AdminUser) -> SyncSourceOut:
    if not payload.password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Mot de passe requis.")
    source = SyncSource(
        name=_clean_name(payload.name), host=payload.host.strip(), port=payload.port,
        share=payload.share.strip().strip("/\\"), username=payload.username.strip(),
        password_encrypted=encrypt(payload.password), domain=payload.domain.strip(),
        folders=_clean_folders(payload.folders), interval_minutes=payload.interval_minutes,
        enabled=payload.enabled, created_by=user.id, last_stats={},
    )
    db.add(source)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Une source porte déjà ce nom.") from exc
    await sync.enqueue_sync(db, source.id)  # première synchronisation tout de suite
    await db.commit()
    return (await _out(db, [source], full=True))[0]


@router.patch("/{source_id}", response_model=SyncSourceOut)
async def update_source(source_id: int, payload: SyncSourceIn, db: DbSession, _: AdminUser) -> SyncSourceOut:
    source = await _get(db, source_id)
    old_name, new_name = source.name, _clean_name(payload.name)
    connection_changed = (
        (source.host, source.port, source.share, source.folders)
        != (payload.host.strip(), payload.port, payload.share.strip().strip("/\\"), _clean_folders(payload.folders))
    )
    source.name, source.host, source.port = new_name, payload.host.strip(), payload.port
    source.share, source.username = payload.share.strip().strip("/\\"), payload.username.strip()
    source.domain, source.folders = payload.domain.strip(), _clean_folders(payload.folders)
    source.interval_minutes, source.enabled = payload.interval_minutes, payload.enabled
    if payload.password:
        source.password_encrypted = encrypt(payload.password)
        connection_changed = True
    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Une source porte déjà ce nom.") from exc

    if new_name != old_name:
        # Le nom est le dossier racine des documents : chemins et contexte des passages suivent
        await db.execute(
            update(Document)
            .where(Document.source_id == source_id)
            .values(path=func.left(new_name + "/" + Document.source_path, 1000))
        )
        await db.execute(
            text("""
                UPDATE document_chunks SET context = :new || substr(context, length(:old) + 1)
                WHERE document_id IN (SELECT id FROM documents WHERE source_id = :source_id)
                  AND (starts_with(context, :old || ' › ') OR starts_with(context, :old || ' · '))
            """),
            {"new": f"Dossier : {new_name}", "old": f"Dossier : {old_name}", "source_id": source_id},
        )
    if connection_changed and source.enabled:
        await sync.enqueue_sync(db, source.id)
    await db.commit()
    return (await _out(db, [source], full=True))[0]


@router.post("/{source_id}/sync", response_model=SyncSourceOut)
async def sync_now(source_id: int, db: DbSession, _: AdminUser) -> SyncSourceOut:
    source = await _get(db, source_id)
    await sync.enqueue_sync(db, source.id)
    await db.commit()
    return (await _out(db, [source], full=True))[0]


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_id: int, db: DbSession, _: AdminUser) -> Response:
    """Retire la source et ses documents de la base (rien n'est supprimé sur le NAS)."""
    source = await _get(db, source_id)
    keys = set((await db.scalars(select(Document.storage_key).where(Document.source_id == source_id))).all())
    # Synchronisation en attente ou en cours : annulée
    for job in (await db.scalars(
        select(Job).where(Job.kind == JobKind.SYNC_SOURCE, Job.status.in_(ACTIVE_STATUSES))
    )).all():
        if int(job.payload.get("source_id", 0)) == source_id:
            job.status = JobStatus.CANCELLED
    await db.delete(source)  # documents et passages : supprimés en cascade
    await db.commit()
    await knowledge.delete_files_if_unused(db, keys)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

