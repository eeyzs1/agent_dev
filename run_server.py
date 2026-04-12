import logging
import os

import uvicorn


def main() -> None:
    log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s %(levelname)-8s %(name)-30s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    reload_flag = os.environ.get("UVICORN_RELOAD", "true").lower() in ("true", "1", "yes")
    host = os.environ.get("UVICORN_HOST", "0.0.0.0")
    port = int(os.environ.get("UVICORN_PORT", "8000"))
    workers = int(os.environ.get("UVICORN_WORKERS", "1"))

    if workers > 1:
        reload_flag = False

    logging.getLogger(__name__).info(
        "Starting AI R&D System: host=%s port=%d reload=%s workers=%d log_level=%s",
        host, port, reload_flag, workers, log_level,
    )

    uvicorn.run(
        "src.api.app:create_app",
        factory=True,
        host=host,
        port=port,
        reload=reload_flag,
        workers=workers,
    )


if __name__ == "__main__":
    main()
