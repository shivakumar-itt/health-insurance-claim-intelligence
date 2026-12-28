"""Application factory. Run with ``python -m app`` (see ``app/__main__.py``)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Final

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.error_handlers import register_exception_handlers
from app.api.middleware import install_request_context
from app.api.routes import analysis, cases, chat, health, plans
from app.container import build_container, close_container
from app.core.logging import configure_logging
from app.core.settings import Settings

DISTRIBUTION_NAME: Final = "claim-intelligence-backend"
ALLOWED_METHODS: Final = ("GET", "POST", "DELETE")


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else Settings()
    configure_logging(resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = build_container(resolved)
        app.state.container = container
        if resolved.docling_preload:
            container.preload_document_parser()
        try:
            yield
        finally:
            close_container(container)

    prefix = resolved.api_prefix
    docs_enabled = not resolved.is_production
    app = FastAPI(
        title=resolved.app_name,
        version=version(DISTRIBUTION_NAME),
        lifespan=lifespan,
        docs_url=f"{prefix}/docs" if docs_enabled else None,
        openapi_url=f"{prefix}/openapi.json" if docs_enabled else None,
        redoc_url=None,
    )

    # Middleware added last runs first: CORS must wrap everything, including error responses.
    install_request_context(app, resolved.request_id_header)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_allowed_origins,
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=["Content-Type", resolved.request_id_header],
        expose_headers=[resolved.request_id_header],
    )
    register_exception_handlers(app)
    app.include_router(health.router, prefix=prefix)
    app.include_router(cases.router, prefix=prefix)
    app.include_router(analysis.router, prefix=prefix)
    app.include_router(chat.router, prefix=prefix)
    app.include_router(plans.router, prefix=prefix)
    return app
