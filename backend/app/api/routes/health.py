from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(db: DbSession) -> dict[str, object]:
    try:
        await db.execute(text("SELECT 1"))
        database = True
    except Exception:  # noqa: BLE001 - on veut juste un état ok/ko
        database = False
    return {
        "status": "ok" if database else "degraded",
        "env": get_settings().jarvis_env,
        "database": database,
    }
