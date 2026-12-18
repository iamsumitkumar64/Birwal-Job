import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from feature.analytics.analytics_router import analytics_router
from feature.auth.auth_router import auth_router
from feature.events.ws_router import ws_router
from feature.mcp import mcp_server
from feature.outreach.outreach_router import outreach_router
from feature.scraper.scraper_router import scraper_router
from feature.templates.controller import router as templates_router
from infrastructure.database.config.config import settings
from infrastructure.database.init_db import init_db_async
from infrastructure.service.events.event_bus import listen_pg_events


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production_secrets()
    await init_db_async()
    stop_event = asyncio.Event()
    listener_task = asyncio.create_task(listen_pg_events(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        listener_task.cancel()
        try:
            await listener_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="TJob — HR Lead Discovery & Outreach",
    description="Zero-fabrication HR email discovery, multi-layer verification, bounce suppression, and safe outreach.",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/", tags=["Health"])
def read_root():
    return {"status": "online", "service": "TJob HR Outreach API", "docs": "/docs"}


app.include_router(auth_router)
app.include_router(scraper_router)
app.include_router(outreach_router)
app.include_router(analytics_router)
app.include_router(templates_router)
app.include_router(ws_router)
app.mount("/mcp/rag", mcp_server.streamable_http_app())
