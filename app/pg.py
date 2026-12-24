"""Postgres connections for the worker scripts, for Neon or a self-hosted server.

The connection string's ``sslmode`` decides whether to use SSL:
``sslmode=disable`` (a database on the same server, e.g. localhost) connects
without it; anything else, including no sslmode at all, requires it, as Neon does.
"""

import os
import urllib.parse
from typing import Optional

import pg8000.native

NO_SSL_MODES = {"disable", "allow"}


def connection_args(db_url: str) -> dict:
    parsed = urllib.parse.urlparse(db_url)
    sslmode = (urllib.parse.parse_qs(parsed.query).get("sslmode") or [""])[0].lower()
    return {
        # Special characters in the user name or password arrive %-encoded
        "user": urllib.parse.unquote(parsed.username or ""),
        "password": urllib.parse.unquote(parsed.password) if parsed.password else None,
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": urllib.parse.unquote(parsed.path[1:]),
        "ssl_context": None if sslmode in NO_SSL_MODES else True,
    }


def connect(db_url: Optional[str] = None, timeout: Optional[float] = None) -> pg8000.native.Connection:
    db_url = db_url or os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL missing in .env")
    return pg8000.native.Connection(**connection_args(db_url), timeout=timeout)


def describe(db_url: Optional[str] = None) -> str:
    """Which database a URL points at, without the password: for logs and reports."""
    args = connection_args(db_url or os.getenv("DATABASE_URL", ""))
    ssl = "SSL" if args["ssl_context"] else "no SSL"
    return f"{args['host']}:{args['port']}/{args['database']} ({ssl})"
