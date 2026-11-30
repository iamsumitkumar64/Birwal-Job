from fastapi import APIRouter
from feature.analytics.get_stats.controller import router as stats_router

analytics_router = APIRouter(prefix="/analytics", tags=["Analytics"])

analytics_router.include_router(stats_router)

