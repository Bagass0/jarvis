"""Worker : tâches de fond (table `jobs`) et relevés de monitoring (service `worker`).

    python -m app.worker

Une tâche à la fois, par priorité puis par ordre d'arrivée : téléchargements de modèles et
indexation des documents (les pièces jointes du chat passent avant les imports de dossiers).
Les synchronisations de NAS ont leur propre file, en parallèle : la lecture d'un gros partage ne
bloque pas l'indexation (ni les pièces jointes du chat).
"""

import asyncio
import logging
import time
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.llm.provider import ProviderError
from app.llm.registry import get_llm_provider
from app.models.job import Job, JobKind, JobStatus
from app.models.llm import LLMModel, Provider
from app.models.monitoring import EventLevel
from app.services.knowledge import KnowledgeError, index_document
from app.services.llm_service import apply_model_info, ensure_model_info
from app.services.monitoring import Monitor, log_event
from app.services.providers import enqueue_missing_models
from app.services.sync import SyncError, run_sync, scheduler_loop

logger = logging.getLogger("jarvis.worker")

POLL_SECONDS = 1.0
PROGRESS_EVERY_SECONDS = 0.5


class JobCancelled(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


async def requeue_interrupted() -> None:
    """Tâches « en cours » lors d'un arrêt du worker : on les reprend (Ollama reprend le téléchargement)."""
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
async def run_pull_model(job_id: int, payload: dict[str, Any]) -> None:
    tag = str(payload["tag"])
    async with SessionLocal() as db:
        provider = await db.get(Provider, int(payload["provider_id"]))
    if provider is None:
        raise ProviderError("Serveur introuvable.")
    client = get_llm_provider(provider)

    logger.info("⬇ %s → %s", tag, provider.name)
    last_save = 0.0
    last_logged_tenth = -1
    # aclosing : en cas d'annulation, la connexion à Ollama est fermée tout de suite.
    async with aclosing(client.pull(tag)) as stream:  # type: ignore[type-var]
        async for progress in stream:
            now = time.monotonic()
            if now - last_save >= PROGRESS_EVERY_SECONDS:
                last_save = now
                await save_progress(
                    job_id,
                    {
                        "status": progress.status,
                        "completed": progress.completed,
                        "total": progress.total,
                    },
                )
            if progress.total and progress.completed:
                tenth = int(progress.completed / progress.total * 10)
                if tenth != last_logged_tenth:
                    last_logged_tenth = tenth
                    logger.info("  %s : %d %%", tag, tenth * 10)

    # Téléchargé : on lit ses capacités et sa taille de contexte pour tous les modèles concernés.
    info = await client.show(tag)
    async with SessionLocal() as db:
        models = await db.scalars(
            select(LLMModel).where(LLMModel.provider_id == provider.id, LLMModel.tag == tag)
        )
        for model in models.all():
            apply_model_info(model, info)
        await db.commit()
    await save_progress(job_id, {"status": "success", "completed": None, "total": None})
    logger.info("✔ %s prêt sur %s", tag, provider.name)
    await log_event(EventLevel.INFO, provider.name, f"Modèle {tag} téléchargé.")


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
    JobKind.PULL_MODEL: run_pull_model,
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
        if kind == JobKind.PULL_MODEL:
            await log_event(
                EventLevel.ERROR, "téléchargements", f"Échec de {payload.get('tag', '?')} : {exc}"
            )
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


async def pull_missing_models(attempts: int = 12, delay: float = 5.0) -> None:
    """Prod : au démarrage, télécharge les modèles activés absents du serveur utilisé.

    Une installation neuve récupère ainsi ses modèles toute seule (progression visible dans
    Administration › Serveurs). Le serveur peut démarrer après le worker : on réessaie une minute,
    puis on laisse faire le bouton « Les télécharger ».
    """
    for attempt in range(attempts):
        try:
            async with SessionLocal() as db:
                primary = await db.scalar(select(Provider).where(Provider.is_primary.is_(True)))
                if primary is None:
                    return
                jobs = await enqueue_missing_models(db, primary)
                if jobs is not None:  # serveur joignable : capacités des modèles déjà présents
                    models = (await db.scalars(
                        select(LLMModel).where(LLMModel.provider_id == primary.id)
                    )).all()
                    for model in models:
                        await ensure_model_info(model)
                await db.commit()
        except Exception:  # noqa: BLE001 - ne doit jamais arrêter le worker
            logger.exception("Vérification des modèles au démarrage impossible")
            return
        if jobs is not None:
            if jobs:
                logger.info("%d modèle(s) à télécharger sur « %s » : %s", len(jobs), primary.name,
                            ", ".join(str(j.payload.get("tag")) for j in jobs))
            return
        if attempt < attempts - 1:
            await asyncio.sleep(delay)
    logger.warning("« %s » injoignable : modèles à télécharger depuis Administration › Serveurs", primary.name)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # pas une ligne par appel à Ollama
    logger.info("Worker Jarvis démarré")
    await requeue_interrupted()
    startup = [pull_missing_models()] if get_settings().pull_models_on_start else []
    # Les boucles tournent en parallèle : un long téléchargement ne bloque pas les relevés,
    # une synchronisation de NAS ne bloque pas l'indexation.
    await asyncio.gather(
        job_loop(MAIN_KINDS), job_loop(SYNC_KINDS), scheduler_loop(), Monitor().run(), *startup
    )


if __name__ == "__main__":
    asyncio.run(main())
