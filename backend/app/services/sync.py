"""Synchronisation d'un NAS (partage SMB) avec la base de connaissances.

Lecture seule : Jarvis ne modifie ni ne supprime jamais rien sur le NAS. À chaque passage :
- fichiers nouveaux → téléchargés et indexés ;
- fichiers modifiés (taille ou date différente) → retéléchargés et réindexés si le contenu a changé ;
- fichiers disparus → retirés de la base (sauf si l'analyse du NAS a rencontré une erreur).
Seuls les fichiers nouveaux ou modifiés sont lus : une synchronisation sans changement est rapide.
"""

import asyncio
import logging
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from typing import Any

import smbclient
from smbprotocol import exceptions as smb_errors
from smbprotocol.header import NtStatus
from sqlalchemy import select

from app.core.crypto import decrypt
from app.db.session import SessionLocal
from app.models.job import ACTIVE_STATUSES, Job, JobKind, JobStatus
from app.models.knowledge import Document, DocumentScope, DocumentStatus, SyncSource
from app.models.monitoring import EventLevel
from app.services.extraction import SUPPORTED_EXTENSIONS
from app.services.knowledge import (
    KnowledgeError,
    StoredFile,
    delete_files_if_unused,
    enqueue_index,
    is_skipped,
    store_stream,
)
from app.services.monitoring import log_event

logger = logging.getLogger("jarvis.sync")
logging.getLogger("smbprotocol").setLevel(logging.WARNING)  # très bavard en INFO (une ligne par message SMB)
logging.getLogger("spnego").setLevel(logging.WARNING)

# Dossiers techniques des NAS et de Windows, jamais synchronisés
IGNORED_FOLDERS = {"#recycle", "@eadir", "#snapshot", ".snapshot", "$recycle.bin", "system volume information", "@tmp"}
PRIORITY_SYNC_JOB = -2
MTIME_TOLERANCE = 2.0  # secondes (précision variable selon les NAS)


class SyncError(Exception):
    """Erreur lisible : NAS injoignable, identifiants refusés, partage introuvable…"""


@dataclass
class Connection:
    host: str
    share: str
    username: str
    password: str
    domain: str = ""
    port: int = 445

    def unc(self, relative: str = "") -> str:
        path = rf"\\{self.host}\{self.share}"
        if relative.strip("/"):
            path += "\\" + relative.strip("/").replace("/", "\\")
        return path


NOT_FOUND = {
    NtStatus.STATUS_OBJECT_NAME_NOT_FOUND,
    NtStatus.STATUS_OBJECT_PATH_NOT_FOUND,
    NtStatus.STATUS_NOT_FOUND,
    NtStatus.STATUS_BAD_NETWORK_NAME,
}


def explain(exc: BaseException, conn: Connection, *, share_root: bool = False) -> str:
    """Message compréhensible pour une erreur SMB."""
    status = getattr(exc, "ntstatus", None)  # smbclient enveloppe les erreurs du NAS dans SMBOSError
    if isinstance(exc, (smb_errors.LogonFailure, smb_errors.WrongPassword, smb_errors.SMBAuthenticationError)) \
            or status == NtStatus.STATUS_LOGON_FAILURE:
        return "Identifiant ou mot de passe refusé par le NAS."
    if isinstance(exc, smb_errors.PasswordExpired) or status == NtStatus.STATUS_PASSWORD_EXPIRED:
        return "Le mot de passe du compte a expiré sur le NAS."
    not_found = status in NOT_FOUND or isinstance(
        exc, (smb_errors.BadNetworkName, smb_errors.ObjectNameNotFound, smb_errors.ObjectPathNotFound, smb_errors.NotFound)
    )
    if not_found and (share_root or status == NtStatus.STATUS_BAD_NETWORK_NAME or isinstance(exc, smb_errors.BadNetworkName)):
        return f"Partage « {conn.share} » introuvable sur le NAS (vérifie son nom exact)."
    if not_found:
        return "Dossier introuvable sur le NAS."
    if isinstance(exc, smb_errors.AccessDenied) or status == NtStatus.STATUS_ACCESS_DENIED:
        return "Accès refusé : le compte n'a pas le droit de lire ce partage ou ce dossier."
    if isinstance(exc, (OSError, socket.timeout, smb_errors.SMBConnectionClosed, ValueError)):
        hint = " Les noms en « .local » ne fonctionnent pas depuis Docker : utilise l'adresse IP." if conn.host.endswith(".local") else ""
        return (
            f"NAS injoignable à l'adresse {conn.host}. La machine de Jarvis est-elle sur le même réseau "
            f"(ou sur le VPN) ?{hint}"
        )
    return f"Erreur SMB : {exc.__class__.__name__}: {exc}"[:300]


def connect(conn: Connection) -> None:
    username = f"{conn.domain}\\{conn.username}" if conn.domain else conn.username
    try:
        smbclient.register_session(
            conn.host,
            username=username,
            password=conn.password,
            port=conn.port,
            connection_timeout=10,
            auth_protocol="ntlm",
        )
    except Exception as exc:  # noqa: BLE001
        raise SyncError(explain(exc, conn)) from exc
    try:
        smbclient.listdir(conn.unc())  # vérifie aussi le partage et les droits
    except Exception as exc:  # noqa: BLE001
        disconnect(conn)
        raise SyncError(explain(exc, conn, share_root=True)) from exc


def disconnect(conn: Connection) -> None:
    try:
        smbclient.delete_session(conn.host, port=conn.port)
    except Exception:  # noqa: BLE001
        pass


def list_folders(conn: Connection, relative: str = "") -> list[str]:
    """Sous-dossiers directs (pour choisir quoi synchroniser dans l'interface)."""
    connect(conn)
    try:
        entries = smbclient.scandir(conn.unc(relative))
        return sorted(
            (e.name for e in entries if e.is_dir() and e.name.lower() not in IGNORED_FOLDERS and not e.name.startswith(".")),
            key=str.lower,
        )
    except Exception as exc:  # noqa: BLE001
        raise SyncError(explain(exc, conn)) from exc
    finally:
        disconnect(conn)


@dataclass
class ScanResult:
    files: dict[str, tuple[int, float]] = field(default_factory=dict)  # chemin → (taille, date)
    errors: list[str] = field(default_factory=list)  # dossiers illisibles
    unsupported: int = 0


def scan(conn: Connection, folders: list[str]) -> ScanResult:
    """Inventaire des fichiers pris en charge (sans les télécharger)."""
    result = ScanResult()

    def walk(relative: str) -> None:
        try:
            entries = list(smbclient.scandir(conn.unc(relative)))
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"{relative or '/'} : {explain(exc, conn)}")
            return
        for entry in entries:
            name = entry.name
            child = f"{relative}/{name}" if relative else name
            if entry.is_dir():
                if name.lower() not in IGNORED_FOLDERS and not name.startswith("."):
                    walk(child)
                continue
            if is_skipped(name):
                continue
            if PurePosixPath(name).suffix.lower() not in SUPPORTED_EXTENSIONS:
                result.unsupported += 1
                continue
            try:
                stat = entry.stat()
            except Exception as exc:  # noqa: BLE001
                result.errors.append(f"{child} : {explain(exc, conn)}")
                continue
            result.files[child] = (int(stat.st_size), float(stat.st_mtime))

    for folder in folders or [""]:
        walk(folder.strip("/"))
    return result


def download(conn: Connection, relative: str, extension: str) -> StoredFile:
    try:
        with smbclient.open_file(conn.unc(relative), mode="rb") as remote:
            return store_stream(remote.read, extension)
    except KnowledgeError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SyncError(explain(exc, conn)) from exc


# ---------------------------------------------------------------- synchronisation (worker)
async def _connection(source: SyncSource) -> Connection:
    password = decrypt(source.password_encrypted)
    if password is None:
        raise SyncError("Mot de passe du NAS illisible (la clé du serveur a changé) : ressaisis-le dans l'interface.")
    return Connection(source.host, source.share, source.username, password, source.domain, source.port)


async def _finish(source_id: int, status: str, error: str | None, stats: dict[str, Any] | None = None) -> None:
    async with SessionLocal() as db:
        source = await db.get(SyncSource, source_id)
        if source is None:
            return
        failed_before = bool(source.last_stats.get("failed")) if source.last_stats else False
        source.last_status, source.last_error = status, error
        source.last_sync_at = datetime.now(UTC)
        source.last_stats = stats if stats is not None else {**(source.last_stats or {}), "failed": True}
        name = source.name
        await db.commit()
    # Journal du monitoring : seulement aux changements d'état (pas une alerte par heure si le NAS est éteint)
    if status == "error" and not failed_before:
        await log_event(EventLevel.WARNING, name, f"Synchronisation impossible : {error}")
    elif status != "error" and failed_before:
        await log_event(EventLevel.INFO, name, "Synchronisation rétablie.")


async def run_sync(source_id: int, progress: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
    """Synchronise une source. Toute erreur (NAS injoignable, annulation…) est notée sur la source."""
    try:
        await _run_sync(source_id, progress)
    except SyncError as exc:
        await _finish(source_id, "error", str(exc))
        raise
    except Exception as exc:
        await _finish(source_id, "error", str(exc) or "Synchronisation interrompue.")
        raise


async def _run_sync(source_id: int, progress: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
    async with SessionLocal() as db:
        source = await db.get(SyncSource, source_id)
        if source is None:
            return
        name, folders = source.name, list(source.folders or [])
        conn = await _connection(source)
        source.last_status, source.last_error = "running", None
        await db.commit()
        existing = {
            d.source_path: (d.id, d.source_size, d.source_mtime)
            for d in (await db.scalars(select(Document).where(Document.source_id == source_id))).all()
        }

    await progress({"status": "Analyse du NAS…", "completed": None, "total": None})
    try:
        await asyncio.to_thread(connect, conn)
        found = await asyncio.to_thread(scan, conn, folders)
    except BaseException:
        await asyncio.to_thread(disconnect, conn)
        raise

    stats: dict[str, Any] = {
        "seen": len(found.files), "added": 0, "updated": 0, "removed": 0,
        "unsupported": found.unsupported, "skipped": [], "errors": found.errors[:20],
    }
    to_fetch = [
        path for path, (size, mtime) in found.files.items()
        if path not in existing
        or existing[path][1] != size
        or abs((existing[path][2] or 0) - mtime) > MTIME_TOLERANCE
    ]
    try:
        for i, relative in enumerate(to_fetch):
            await progress({"status": f"Lecture des fichiers nouveaux ou modifiés : {i} / {len(to_fetch)}", "completed": i, "total": len(to_fetch)})
            size, mtime = found.files[relative]
            extension = PurePosixPath(relative).suffix.lower()
            try:
                stored = await asyncio.to_thread(download, conn, relative, extension)
            except (SyncError, KnowledgeError) as exc:
                stats["skipped"].append({"path": relative, "reason": str(exc)})
                continue
            old_key = None
            async with SessionLocal() as db:
                if relative in existing:
                    document = await db.get(Document, existing[relative][0])
                    if document is None:
                        continue
                    if document.sha256 != stored.sha256:  # contenu réellement modifié
                        old_key = document.storage_key
                        document.sha256, document.storage_key = stored.sha256, stored.storage_key
                        document.size_bytes = stored.size
                        document.status, document.error = DocumentStatus.QUEUED, None
                        enqueue_index(db, document)
                        stats["updated"] += 1
                    document.source_size, document.source_mtime = size, mtime
                    document.file_modified_at = datetime.fromtimestamp(mtime, UTC)
                else:
                    document = Document(
                        scope=DocumentScope.LIBRARY,
                        source_id=source_id,
                        path=f"{name}/{relative}"[:1000],
                        filename=PurePosixPath(relative).name[:300],
                        extension=extension,
                        size_bytes=stored.size,
                        sha256=stored.sha256,
                        storage_key=stored.storage_key,
                        file_modified_at=datetime.fromtimestamp(mtime, UTC),
                        source_path=relative[:1000],
                        source_size=size,
                        source_mtime=mtime,
                        status=DocumentStatus.QUEUED,
                    )
                    db.add(document)
                    await db.flush()
                    enqueue_index(db, document)
                    stats["added"] += 1
                await db.commit()
                if old_key:
                    await delete_files_if_unused(db, {old_key})
    finally:
        await asyncio.to_thread(disconnect, conn)

    # Fichiers disparus du NAS. Prudence : si l'analyse a eu une erreur, ou si le NAS semble
    # soudain vide, on ne retire rien (un partage momentanément inaccessible n'est pas une suppression).
    gone = [path for path in existing if path not in found.files]
    if gone and found.errors:
        stats["removal_skipped"] = "Analyse incomplète : aucun fichier retiré par précaution."
    elif gone and not found.files and len(existing) > 10:
        stats["removal_skipped"] = "Le NAS semble vide : aucun fichier retiré par précaution."
    elif gone:
        async with SessionLocal() as db:
            documents = (
                await db.scalars(select(Document).where(Document.source_id == source_id, Document.source_path.in_(gone)))
            ).all()
            keys = {d.storage_key for d in documents}
            for document in documents:
                await db.delete(document)
            await db.commit()
            await delete_files_if_unused(db, keys)
        stats["removed"] = len(gone)

    stats["skipped"] = stats["skipped"][:50]
    problems = len(found.errors) + len(stats["skipped"])
    await _finish(
        source_id,
        "ok" if not problems else "warning",
        None if not problems else f"{problems} fichier(s) ou dossier(s) n'ont pas pu être lus.",
        stats,
    )
    if stats["added"] or stats["updated"] or stats["removed"]:
        await log_event(
            EventLevel.INFO,
            name,
            f"Synchronisation : {stats['added']} ajouté(s), {stats['updated']} modifié(s), {stats['removed']} retiré(s).",
        )
    logger.info("✔ synchronisation « %s » : %s", name, {k: v for k, v in stats.items() if k in ("seen", "added", "updated", "removed")})


# ---------------------------------------------------------------- planification
async def enqueue_sync(db: Any, source_id: int) -> Job:
    """Programme une synchronisation (sans doublon). L'appelant fait le commit."""
    existing = await db.scalar(
        select(Job).where(
            Job.kind == JobKind.SYNC_SOURCE,
            Job.status.in_(ACTIVE_STATUSES),
            Job.payload["source_id"].as_integer() == source_id,
        )
    )
    if existing is not None:
        return existing
    job = Job(kind=JobKind.SYNC_SOURCE, payload={"source_id": source_id}, status=JobStatus.QUEUED,
              priority=PRIORITY_SYNC_JOB, progress={})
    db.add(job)
    await db.flush()
    return job


async def schedule_due_syncs() -> None:
    """Programme les synchronisations arrivées à échéance (appelé chaque minute par le worker)."""
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        sources = (await db.scalars(select(SyncSource).where(SyncSource.enabled.is_(True)))).all()
        for source in sources:
            due = source.last_sync_at is None or now - source.last_sync_at >= timedelta(minutes=source.interval_minutes)
            if due:
                await enqueue_sync(db, source.id)
        await db.commit()


async def scheduler_loop() -> None:
    while True:
        try:
            await schedule_due_syncs()
        except Exception:  # noqa: BLE001 - la planification ne doit jamais arrêter le worker
            logger.exception("Planification des synchronisations impossible")
        await asyncio.sleep(60)
