from fastapi import APIRouter

from app.api.routes import (
    admin_downloads,
    admin_models,
    admin_monitoring,
    admin_providers,
    admin_users,
    auth,
    conversations,
    health,
    library,
    models,
    sources,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(models.router)
api_router.include_router(conversations.router)
api_router.include_router(sources.router)  # avant library : /library/sources
api_router.include_router(library.router)
api_router.include_router(library.files_router)
api_router.include_router(admin_models.router)
api_router.include_router(admin_providers.router)
api_router.include_router(admin_downloads.router)
api_router.include_router(admin_monitoring.router)
api_router.include_router(admin_users.router)
