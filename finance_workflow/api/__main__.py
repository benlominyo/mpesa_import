"""Run the local review API with ``python -m finance_workflow.api``."""

from __future__ import annotations

import argparse
import ipaddress
from pathlib import Path

from .app import create_app


def validate_host(host: str) -> str:
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = host.casefold().rstrip(".") == "localhost"
    if not is_loopback:
        raise ValueError("The API may bind only to a loopback address.")
    return host


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local finance review API")
    parser.add_argument("--workbook", required=True, type=Path)
    parser.add_argument("--host", default="127.0.0.1", type=validate_host)
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--sqlite", type=Path, default=None)
    args = parser.parse_args()

    import uvicorn

    from ..sqlite_store import DEFAULT_SQLITE_PATH

    uvicorn.run(
        create_app(args.workbook, args.sqlite or DEFAULT_SQLITE_PATH),
        host=args.host,
        port=args.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()