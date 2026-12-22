"""Database access for the GUI. The GUI never writes to tables directly: it only CALLs procedures."""
from __future__ import annotations

import os
import time
from contextlib import contextmanager

import pandas as pd
import psycopg2
import psycopg2.pool
import streamlit as st

DEFAULT_DSN = "postgresql://postgres:postgres@localhost:5432/escrow"


def dsn() -> str:
    try:
        if "DATABASE_URL" in st.secrets:
            return st.secrets["DATABASE_URL"]
    except Exception:  # no secrets.toml: fine
        pass
    return os.environ.get("DATABASE_URL", DEFAULT_DSN)


@st.cache_resource(show_spinner=False)
def _pool(url: str) -> psycopg2.pool.ThreadedConnectionPool:
    return psycopg2.pool.ThreadedConnectionPool(1, 12, url, options="-c search_path=escrow,public",
                                                connect_timeout=5)


@contextmanager
def connection():
    """A pooled autocommit connection. Broken connections (e.g. after a server
    restart in the crash-recovery demo) are thrown away instead of reused."""
    pool = _pool(dsn())
    conn = pool.getconn()
    if conn.closed:
        pool.putconn(conn, close=True)
        conn = pool.getconn()
    conn.autocommit = True
    try:
        yield conn
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        pool.putconn(conn, close=True)
        conn = None
        raise
    finally:
        if conn is not None:
            pool.putconn(conn)


def _retry(fn):
    """Run fn(); if the connection was dead, try once more on a fresh one."""
    try:
        return fn()
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        return fn()


def df(sql: str, params=None) -> pd.DataFrame:
    def run():
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [c.name for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
    return _retry(run)


def timed_df(sql: str, params=None) -> tuple[pd.DataFrame, float]:
    t = time.perf_counter()
    out = df(sql, params)
    return out, (time.perf_counter() - t) * 1000


def one(sql: str, params=None):
    def run():
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            return None if row is None else dict(zip([c.name for c in cur.description], row))
    return _retry(run)


def scalar(sql: str, params=None):
    def run():
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
            return row[0] if row else None
    return _retry(run)


def call(sql: str, params=None) -> tuple[bool, object]:
    """Run one CALL. Returns (True, first OUT value) or (False, friendly error message)."""
    def run():
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone() if cur.description else None
            return True, (row[0] if row else None)
    try:
        return _retry(run)
    except psycopg2.Error as e:
        msg = (e.diag.message_primary if e.diag and e.diag.message_primary else str(e)).strip()
        return False, msg


SCHEMA_VERSION = 2   # must match the INSERT at the end of sql/01_schema.sql


def schema_version() -> int:
    """Version of the database schema; 1 for databases built before versioning existed."""
    has = scalar("SELECT to_regclass('escrow.schema_info') IS NOT NULL")
    return scalar("SELECT max(version) FROM escrow.schema_info") if has else 1


def check_connection() -> str | None:
    try:
        scalar("SELECT 1 FROM escrow.job LIMIT 1")
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)
