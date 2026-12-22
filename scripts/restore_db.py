"""
Recover the escrow database from a backup file made by backup_db.py.

    python scripts/restore_db.py                          # newest file in backups/
    python scripts/restore_db.py backups/escrow_2026-12-22_1200.dump

Works whatever was deleted: rows, tables, procedures, the whole schema, or the
whole database. It rebuilds the database from the file:

  1. drops the database (disconnecting anyone still connected) and creates it empty
  2. re-creates the four group roles if they are missing (the grants need them)
  3. pg_restore: tables, data, procedures, triggers, views, indexes, grants
  4. sets the search_path, runs ANALYZE, and checks row counts and escrow integrity

Everything added after the backup was taken is lost, so take a new backup
before any demo (python scripts/backup_db.py).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import psycopg2
from psycopg2.extensions import make_dsn

from pgtools import ROOT, conn_env, dbname, default_dsn, find_tool

ROLES = ("escrow_client", "escrow_freelancer", "escrow_arbitrator", "escrow_admin")


def latest_backup() -> Path:
    files = sorted((ROOT / "backups").glob("*.dump"), key=lambda p: p.stat().st_mtime)
    if not files:
        raise SystemExit("No .dump files in backups/. Make one with: python scripts/backup_db.py")
    return files[-1]


def restore(dsn: str, file: Path, pg_bin: str | None = None, quiet: bool = False) -> float:
    name = dbname(dsn)
    t = time.perf_counter()
    say = (lambda *_: None) if quiet else print
    pg_restore = find_tool("pg_restore", pg_bin, dsn)   # find it before dropping anything

    admin = psycopg2.connect(make_dsn(dsn, dbname="postgres"))
    admin.autocommit = True
    cur = admin.cursor()
    say(f"[1/4] Re-creating database {name} ...")
    cur.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')     # FORCE: disconnects the app too
    cur.execute(f'CREATE DATABASE "{name}"')
    for r in ROLES:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (r,))
        if not cur.fetchone():
            cur.execute(f'CREATE ROLE "{r}" NOLOGIN')
    admin.close()
    say("[2/4] Group roles are in place")

    say(f"[3/4] Restoring {file.name} ...")
    args, env = conn_env(dsn)
    res = subprocess.run([pg_restore, *args, "-d", name, "--no-owner", "--exit-on-error", str(file)],
                         env=env, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr, file=sys.stderr)
        raise SystemExit("pg_restore failed (see above)")

    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(f'ALTER DATABASE "{name}" SET search_path = escrow, public')
    cur.execute("ANALYZE")
    conn.close()
    say("[4/4] search_path set, statistics refreshed")
    return time.perf_counter() - t


def verify(dsn: str) -> tuple[dict[str, int], int]:
    conn = psycopg2.connect(dsn, options="-c search_path=escrow,public")
    cur = conn.cursor()
    out = {}
    for t in ("users", "job", "bid", "milestone", "payment", "dispute", "audit_log"):
        cur.execute(f"SELECT count(*) FROM {t}")
        out[t] = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM fn_escrow_integrity()")
    bad = cur.fetchone()[0]
    conn.close()
    return out, bad


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", help="backup file (.dump); default: newest in backups/")
    ap.add_argument("--dsn", default=default_dsn())
    ap.add_argument("--pg-bin", help=r'folder with pg_restore, e.g. "C:\Program Files\PostgreSQL\18\bin"')
    ap.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    args = ap.parse_args()

    file = Path(args.file) if args.file else latest_backup()
    if not file.exists():
        raise SystemExit(f"File not found: {file}")
    if not args.yes:
        ans = input(f"This REPLACES database '{dbname(args.dsn)}' with the backup {file.name}. Type yes to continue: ")
        if ans.strip().lower() != "yes":
            raise SystemExit("Cancelled")

    secs = restore(args.dsn, file, args.pg_bin)
    rows, bad = verify(args.dsn)
    print("\nRecovered:", ", ".join(f"{k} {v:,}" for k, v in rows.items()))
    print(f"Escrow integrity problems: {bad}")
    print(f"Done in {secs:.1f}s. Reload the app in the browser.")


if __name__ == "__main__":
    main()
