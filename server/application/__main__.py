import logging

import uvicorn

from .app import create_app
from .config import get_settings

QUIET_PATHS = ("/api/health", "/metrics")


class _QuietProbes(logging.Filter):
    """Keep health checks and Prometheus scrapes (every few seconds) out of the access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        return not (isinstance(args, tuple) and len(args) >= 3 and args[2] in QUIET_PATHS)


def main() -> None:
    config = get_settings()
    logging.getLogger("uvicorn.access").addFilter(_QuietProbes())
    uvicorn.run(
        create_app(config),
        host=config.host,
        port=config.port,
        log_level=config.log_level,
        ws_max_size=config.max_image_bytes,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
