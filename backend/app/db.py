"""Postgres pool and short query helpers."""
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import settings

_pool: ConnectionPool | None = None


def _configure(conn: psycopg.Connection) -> None:
    register_vector(conn)
    # Stops HNSW from returning too few rows in filtered searches
    conn.execute("SET hnsw.iterative_scan = strict_order")
    conn.execute("SET hnsw.ef_search = 200")
    conn.commit()


def init(url: str = "") -> None:
    global _pool
    url = url or settings.database_url
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(Path(__file__).with_name("schema.sql").read_text())
    _pool = ConnectionPool(url, min_size=1, max_size=20, kwargs={"row_factory": dict_row}, configure=_configure, check=ConnectionPool.check_connection, open=True)


def close() -> None:
    if _pool:
        _pool.close()


def rows(sql: str, params=None) -> list[dict]:
    with _pool.connection() as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def one(sql: str, params=None) -> dict | None:
    found = rows(sql, params)
    return found[0] if found else None


def many(sql: str, params: list) -> None:
    if params:
        with _pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(sql, params)


def js(value) -> Jsonb:
    return Jsonb(value)
