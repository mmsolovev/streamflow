"""ASGI application factory: CORS, exception handlers, routers."""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

# Логи backend — в свой файл, иначе он делит `bot.log` с ботом (подробности
# в utils/logger.py). Ставим ДО импорта роутеров: они вызывают
# `get_logger()` → `configure_logging()` на уровне модуля.
os.environ.setdefault("BOT_LOG_FILE", "backend.log")

from backend.config import get_backend_settings
from services import twitch_http
from services.lotto_vip import prize_loop
from services.seventv_history import history_loop
from services.nickname_styles import StyleWorker
from pipeline.ingest.igdb_api import igdb_pool
from backend.routers import (
    admin,
    auth,
    bot_commands,
    calendar,
    chat_logs,
    games,
    health,
    hltb,
    meta,
    events,
    lotto,
    media,
    movies,
    recommendations,
    releases,
    seventv,
    streams,
    social_links,
    telegram_post_edit,
    users,
    vip,
)
from database.db import AsyncSessionLocal
from backend.security.maintenance import cleanup_expired_sessions_loop, sync_twitch_bans_loop
from services.media_asset_service import ensure_default_social_icons

logger = logging.getLogger("backend.app")


def _error_body(code: str, message: Any) -> dict:
    return {"detail": {"code": code, "message": message}}


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def _handle_http_exception(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail:
            return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=exc.headers)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body("error", detail),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=_error_body("validation_error", exc.errors()),
        )


def create_app() -> FastAPI:
    settings = get_backend_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with twitch_http.pool(), igdb_pool(requests_per_second=2), workers(app):
            yield

    @asynccontextmanager
    async def workers(app: FastAPI):
        app.state.styles = StyleWorker()
        style_task = asyncio.create_task(app.state.styles.run())
        history_task = asyncio.create_task(history_loop())
        lotto_task = asyncio.create_task(prize_loop())
        cleanup_task = asyncio.create_task(cleanup_expired_sessions_loop())
        ban_sync_task = asyncio.create_task(sync_twitch_bans_loop())
        try:
            try:
                async with AsyncSessionLocal() as session:
                    await ensure_default_social_icons(session)
            except Exception:
                logger.exception("Failed to import placeholder social media icons")
            yield
        finally:
            style_task.cancel()
            history_task.cancel()
            lotto_task.cancel()
            cleanup_task.cancel()
            ban_sync_task.cancel()
            await asyncio.gather(style_task, history_task, lotto_task, cleanup_task, ban_sync_task, return_exceptions=True)

    app = FastAPI(
        title="streamflow API",
        version="0.1.0",
        description="Web backend for the streamflow project (replaces Google Sheets as UI).",
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    if settings.backend_cors_origins:
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.backend_cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    _register_exception_handlers(app)

    prefix = settings.backend_api_prefix.rstrip("/")
    app.include_router(health.router, prefix=prefix)
    app.include_router(games.router, prefix=prefix)
    app.include_router(hltb.router, prefix=prefix)
    app.include_router(streams.router, prefix=prefix)
    app.include_router(lotto.router, prefix=prefix)
    app.include_router(calendar.router, prefix=prefix)
    app.include_router(events.router, prefix=prefix)
    app.include_router(media.router, prefix=prefix)
    app.include_router(movies.router, prefix=prefix)
    app.include_router(social_links.router, prefix=prefix)
    app.include_router(releases.router, prefix=prefix)
    app.include_router(recommendations.router, prefix=f"{prefix}/recs")
    app.include_router(recommendations.router, prefix=f"{prefix}/recommendations", include_in_schema=False)
    app.include_router(bot_commands.router, prefix=prefix)
    app.include_router(chat_logs.router, prefix=prefix)
    app.include_router(meta.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(users.router, prefix=prefix)
    app.include_router(telegram_post_edit.router, prefix=prefix)
    app.include_router(vip.router, prefix=prefix)
    app.include_router(seventv.router, prefix=prefix)

    return app


app = create_app()
