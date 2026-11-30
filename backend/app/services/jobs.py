"""File de tâches de fond (table `jobs`), exécutée par le service `worker`."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import ACTIVE_STATUSES, Job, JobKind, JobStatus
from app.models.llm import Provider
from app.schemas.llm import DownloadOut


async def enqueue_pull(
    db: AsyncSession, provider_id: int, tag: str, model_id: int | None = None
) -> Job:
    """Ajoute un téléchargement à la file (sans doublon si le même est déjà prévu ou en cours).

    L'appelant doit faire le commit.
    """
    existing = await db.scalar(
        select(Job).where(
            Job.kind == JobKind.PULL_MODEL,
            Job.status.in_(ACTIVE_STATUSES),
            Job.payload["provider_id"].as_integer() == provider_id,
            Job.payload["tag"].as_string() == tag,
        )
    )
    if existing is not None:
        return existing
    job = Job(
        kind=JobKind.PULL_MODEL,
        payload={"provider_id": provider_id, "tag": tag, "model_id": model_id},
        status=JobStatus.QUEUED,
        progress={},
    )
    db.add(job)
    await db.flush()
    return job


async def recent_downloads(db: AsyncSession, keep_finished: timedelta = timedelta(minutes=10)) -> Sequence[Job]:
    """Téléchargements en cours, en attente, ou terminés depuis peu."""
    since = datetime.now(UTC) - keep_finished
    result = await db.scalars(
        select(Job)
        .where(
            Job.kind == JobKind.PULL_MODEL,
            or_(Job.status.in_(ACTIVE_STATUSES), Job.finished_at >= since),
        )
        .order_by(Job.id.desc())
        .limit(50)
    )
    return result.all()


async def to_download_out(db: AsyncSession, jobs: Sequence[Job]) -> list[DownloadOut]:
    provider_ids = {int(j.payload.get("provider_id", 0)) for j in jobs}
    names = {
        p.id: p.name
        for p in (await db.scalars(select(Provider).where(Provider.id.in_(provider_ids)))).all()
    }
    return [
        DownloadOut(
            id=job.id,
            status=job.status,
            provider_id=int(job.payload.get("provider_id", 0)),
            provider_name=names.get(int(job.payload.get("provider_id", 0)), "serveur supprimé"),
            tag=str(job.payload.get("tag", "")),
            model_id=job.payload.get("model_id"),
            step=str(job.progress.get("status", "")),
            completed=job.progress.get("completed"),
            total=job.progress.get("total"),
            error=job.error,
            created_at=job.created_at,
            finished_at=job.finished_at,
        )
        for job in jobs
    ]
