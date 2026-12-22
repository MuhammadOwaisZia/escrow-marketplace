"""Finds the PostgreSQL command-line tools (pg_dump, pg_restore, ...) on Windows, macOS and Linux."""
from __future__ import annotations

import glob
import os
import re
import shutil
import sys
from pathlib import Path

from psycopg2.extensions import parse_dsn

ROOT = Path(__file__).resolve().parents[1]


def read_app_dsn() -> str | None:
    """Use the same connection string as the app (app/.streamlit/secrets.toml), if it exists."""
    f = ROOT / "app" / ".streamlit" / "secrets.toml"
    if f.exists():
        m = re.search(r'DATABASE_URL\s*=\s*"([^"]+)"', f.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return None


def default_dsn() -> str:
    """Same connection as the app: DATABASE_URL, else app/.streamlit/secrets.toml, else a local default."""
    return os.environ.get("DATABASE_URL") or read_app_dsn() or "postgresql://postgres:postgres@localhost:5432/escrow"


def describe_dsn_source() -> str:
    if os.environ.get("DATABASE_URL"):
        return "the DATABASE_URL environment variable"
    if read_app_dsn():
        return r"app\.streamlit\secrets.toml"
    return "the built-in default (postgres / postgres) - no secrets.toml found"


def safe_dsn(dsn: str) -> str:
    """The connection string with the password hidden, for printing."""
    p = parse_dsn(dsn)
    return f"user {p.get('user', 'postgres')} on {p.get('host', 'localhost')}:{p.get('port', 5432)}, database {p.get('dbname', 'escrow')}"


def find_tool(name: str, pg_bin: str | None = None) -> str:
    exe = name + (".exe" if sys.platform == "win32" else "")
    if pg_bin:
        p = Path(pg_bin) / exe
        if p.exists():
            return str(p)
        raise SystemExit(f"{exe} not found in {pg_bin}")
    found = shutil.which(name)
    if found:
        return found
    patterns = [r"C:\Program Files\PostgreSQL\*\bin", r"C:\Program Files (x86)\PostgreSQL\*\bin",
                "/usr/lib/postgresql/*/bin", "/Library/PostgreSQL/*/bin", "/opt/homebrew/opt/postgresql*/bin",
                "/Applications/Postgres.app/Contents/Versions/*/bin"]
    candidates = []
    for pat in patterns:
        for d in glob.glob(pat):
            if (Path(d) / exe).exists():
                ver = re.findall(r"\d+", d)
                candidates.append((int(ver[-1]) if ver else 0, str(Path(d) / exe)))
    if candidates:
        return max(candidates)[1]          # newest PostgreSQL version wins
    raise SystemExit(f"Could not find {exe}. Pass --pg-bin, e.g. --pg-bin \"C:\\Program Files\\PostgreSQL\\18\\bin\"")


def conn_env(dsn: str) -> tuple[list[str], dict]:
    """Connection arguments for pg_dump / pg_restore, with the password passed safely via PGPASSWORD."""
    p = parse_dsn(dsn)
    args = []
    if p.get("host"):
        args += ["-h", p["host"]]
    if p.get("port"):
        args += ["-p", str(p["port"])]
    args += ["-U", p.get("user", "postgres")]
    env = dict(os.environ)
    if p.get("password"):
        env["PGPASSWORD"] = p["password"]
    return args, env


def dbname(dsn: str) -> str:
    return parse_dsn(dsn).get("dbname", "escrow")
