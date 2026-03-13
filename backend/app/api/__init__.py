from fastapi import APIRouter

from app.api import sources, templates, reports

api_router = APIRouter(prefix="/api")
api_router.include_router(sources.router, prefix="/sources", tags=["sources"])
api_router.include_router(templates.router, prefix="/templates", tags=["templates"])
api_router.include_router(reports.router, prefix="/reports", tags=["reports"])
