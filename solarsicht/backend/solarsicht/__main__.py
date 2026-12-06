"""Entry point: ``python -m solarsicht``."""

from __future__ import annotations

import logging
import os

import uvicorn


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(
        "solarsicht.api:app",
        # Desktop-Version ohne Login: nie aus dem Netz erreichbar machen.
        host=(
            "127.0.0.1"
            if os.environ.get("SOLARSICHT_DESKTOP", "").lower() in ("1", "true", "yes", "on")
            else os.environ.get("HOST", "0.0.0.0")
        ),
        port=port,
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
