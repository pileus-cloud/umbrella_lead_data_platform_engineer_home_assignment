"""Database access helpers: a shared SQLAlchemy engine plus a raw psycopg
connection for the COPY bulk-load fast-path."""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache

import psycopg
from sqlalchemy import Engine, create_engine

from cloudcost.config import settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Process-wide SQLAlchemy engine (pooled)."""
    return create_engine(settings.sqlalchemy_url, future=True)


@contextmanager
def raw_connection():
    """A raw psycopg connection (committed on clean exit, rolled back on error).

    Used by the loader's COPY path, which is far faster than row-by-row inserts.
    """
    conn = psycopg.connect(settings.psycopg_dsn)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
