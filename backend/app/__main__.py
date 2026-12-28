"""Entry point: ``python -m app``. Host, port and reload come from Settings."""

from __future__ import annotations

import uvicorn

from app.core.settings import Settings


def main() -> None:
    settings = Settings()
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_reload,
        log_config=None,  # app.core.logging configures logging inside create_app
        access_log=False,  # the request-context middleware writes structured access logs
    )


if __name__ == "__main__":
    main()
