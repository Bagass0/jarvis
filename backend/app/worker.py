"""Worker : tâches de fond (table `jobs`) et relevés de monitoring (service `worker`).

    python -m app.worker

Une tâche à la fois, par priorité puis par ordre d'arrivée : indexation des documents (les pièces
jointes du chat passent avant les imports de dossiers).
Les synchronisations de NAS ont leur propre file, en parallèle : la lecture d'un gros partage ne
bloque pas l'indexation (ni les pièces jointes du chat).
"""

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.llm.provider import ProviderError
from app.models.job import Job, JobKind, JobStatus
from app.services.knowledge import KnowledgeError, index_document
from app.services.monitoring import Monitor
from app.services.sync import SyncError, run_sync, scheduler_loop

logger = logging.getLogger("jarvis.worker")

POLL_SECONDS = 1.0
PROGRESS_EVERY_SECONDS = 0.5


class JobCancelled(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


async def requeue_interrupted() -> None:
    """Tâches « en cours » lors d'un arrêt du worker : on les reprend."""
    async with SessionLocal() as db:
        result = await db.execute(
            update(Job).where(Job.status == JobStatus.RUNNING).values(status=JobStatus.QUEUED)
        )
        await db.commit()
        if result.rowcount:
            logger.info("%d tâche(s) interrompue(s) remise(s) en file", result.rowcount)


async def claim_next(kinds: set[JobKind]) -> tuple[int, JobKind, dict[str, Any]] | None:
    """Prend la plus ancienne tâche en attente (verrou : sûr avec plusieurs workers)."""
    async with SessionLocal() as db:
        job = await db.scalar(
            select(Job)
            .where(Job.status == JobStatus.QUEUED, Job.kind.in_(kinds))
            .order_by(Job.priority.desc(), Job.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            return None
        job.status = JobStatus.RUNNING
        job.started_at = _now()
        job.error = None
        await db.commit()
        return job.id, job.kind, dict(job.payload)


async def save_progress(job_id: int, progress: dict[str, Any]) -> None:
    """Enregistre la progression ; lève JobCancelled si la tâche a été annulée entre-temps."""
    async with SessionLocal() as db:
        job = await db.get(Job, job_id)
        if job is None or job.status == JobStatus.CANCELLED:
            raise JobCancelled
        job.progress = progress
        await db.commit()


async def finish(job_id: int, status: JobStatus, error: str | None = None) -> None:
    async with SessionLocal() as db:
        job = await db.get(Job, job_id)
        if job is None or job.status == JobStatus.CANCELLED:
            return
        job.status = status
        job.error = error
        job.finished_at = _now()
        await db.commit()


# ---------------------------------------------------------------- tâches
async def run_index_document(job_id: int, payload: dict[str, Any]) -> None:
    try:
        await index_document(int(payload["document_id"]))
    except KnowledgeError as exc:
        raise ProviderError(str(exc)) from exc  # même traitement : tâche en erreur, message lisible


async def run_sync_source(job_id: int, payload: dict[str, Any]) -> None:
    last_save = 0.0

    async def progress(value: dict[str, Any]) -> None:
        nonlocal last_save
        now = time.monotonic()
        if now - last_save >= PROGRESS_EVERY_SECONDS or value.get("completed") is None:
            last_save = now
            await save_progress(job_id, value)  # lève JobCancelled si annulée

    try:
        await run_sync(int(payload["source_id"]), progress)
    except SyncError as exc:
        raise ProviderError(str(exc)) from exc


HANDLERS = {
    JobKind.INDEX_DOCUMENT: run_index_document,
    JobKind.SYNC_SOURCE: run_sync_source,
}
SYNC_KINDS = {JobKind.SYNC_SOURCE}
MAIN_KINDS = set(JobKind) - SYNC_KINDS


async def run_job(job_id: int, kind: JobKind, payload: dict[str, Any]) -> None:
    try:
        await HANDLERS[kind](job_id, payload)
    except JobCancelled:
        logger.info("✖ tâche %d annulée", job_id)
        return
    except ProviderError as exc:
        logger.warning("✖ tâche %d : %s", job_id, exc)
        await finish(job_id, JobStatus.ERROR, str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - une tâche en échec ne doit pas arrêter le worker
        logger.exception("✖ tâche %d : erreur inattendue", job_id)
        await finish(job_id, JobStatus.ERROR, f"Erreur inattendue : {exc}")
        return
    await finish(job_id, JobStatus.DONE)


async def job_loop(kinds: set[JobKind]) -> None:
    while True:
        try:
            claimed = await claim_next(kinds)
        except Exception:  # noqa: BLE001 - BDD momentanément indisponible : on réessaie
            logger.exception("Lecture de la file impossible, nouvel essai dans 5 s")
            await asyncio.sleep(5)
            continue
        if claimed is None:
            await asyncio.sleep(POLL_SECONDS)
            continue
        await run_job(*claimed)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # pas une ligne par appel HTTP
    logger.info("Worker Jarvis démarré")
    await requeue_interrupted()
    # Les boucles tournent en parallèle : une longue indexation ne bloque pas les relevés,
    # une synchronisation de NAS ne bloque pas l'indexation.
    await asyncio.gather(job_loop(MAIN_KINDS), job_loop(SYNC_KINDS), scheduler_loop(), Monitor().run())


if __name__ == "__main__":
    asyncio.run(main())
