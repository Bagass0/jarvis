"""Suivi des téléchargements de modèles (exécutés en arrière-plan par le service `worker`)."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status

from app.api.deps import DbSession, SuperAdminUser
from app.models.job import Job, JobKind, JobStatus
from app.schemas.llm import DownloadOut
from app.services.jobs import recent_downloads, to_download_out

router = APIRouter(prefix="/admin/downloads", tags=["admin: téléchargements"])


@router.get("", response_model=list[DownloadOut])
async def list_downloads(db: DbSession, _: SuperAdminUser) -> list[DownloadOut]:
    """En cours, en attente, ou terminés depuis moins de 10 minutes."""
    return await to_download_out(db, await recent_downloads(db))


@router.post("/{job_id}/cancel", response_model=DownloadOut)
async def cancel_download(job_id: int, db: DbSession, _: SuperAdminUser) -> DownloadOut:
    job = await db.get(Job, job_id)
    if job is None or job.kind != JobKind.PULL_MODEL:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Téléchargement introuvable.")
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        # Le worker vérifie ce statut pendant le téléchargement et s'arrête de lui-même.
        job.status = JobStatus.CANCELLED
        job.finished_at = datetime.now(UTC)
        await db.commit()
    return (await to_download_out(db, [job]))[0]
