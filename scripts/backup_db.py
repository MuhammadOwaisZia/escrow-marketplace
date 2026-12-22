"""
Back up the escrow database to a file with pg_dump.

    python scripts/backup_db.py
    python scripts/backup_db.py --sql             # also write a readable plain-SQL copy

Writes backups/escrow_YYYY-MM-DD_HHMM.dump (custom format: compressed, and pg_restore
can restore all of it or just one table). The connection string is read from
app/.streamlit/secrets.toml, the DATABASE_URL variable, or --dsn.

To recover, see scripts/restore_db.py.
"""
from __future__ import annotations

import argparse
import subprocess
import time
from datetime import datetime

import psycopg2

from pgtools import ROOT, conn_env, dbname, default_dsn, find_tool


def counts(dsn: str) -> dict[str, int]:
    conn = psycopg2.connect(dsn, options="-c search_path=escrow,public")
    cur = conn.cursor()
    out = {}
    for t in ("users", "job", "bid", "milestone", "payment", "dispute", "audit_log"):
        cur.execute(f"SELECT count(*) FROM {t}")
        out[t] = cur.fetchone()[0]
    conn.close()
    return out


def backup(dsn: str, out_dir, pg_bin: str | None = None, plain_sql: bool = False, name: str | None = None):
    pg_dump = find_tool("pg_dump", pg_bin, dsn)
    args, env = conn_env(dsn)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = name or f"escrow_{datetime.now():%Y-%m-%d_%H%M}"
    target = out_dir / f"{stamp}.dump"
    t = time.perf_counter()
    # -Fc custom format · --no-owner so it restores under any user name
    subprocess.run([pg_dump, *args, "-d", dbname(dsn), "-Fc", "--no-owner", "-f", str(target)], env=env, check=True)
    files = [target]
    if plain_sql:
        sql = out_dir / f"{stamp}.sql"
        subprocess.run([pg_dump, *args, "-d", dbname(dsn), "--no-owner", "-f", str(sql)], env=env, check=True)
        files.append(sql)
    return files, time.perf_counter() - t


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=default_dsn())
    ap.add_argument("--out", default=str(ROOT / "backups"), help="folder for the backup files")
    ap.add_argument("--name", help="file name without extension (default: escrow_<date>_<time>)")
    ap.add_argument("--sql", action="store_true", help="also write a plain .sql file you can open in pgAdmin")
    ap.add_argument("--pg-bin", help=r'folder with pg_dump, e.g. "C:\Program Files\PostgreSQL\18\bin"')
    args = ap.parse_args()

    from pathlib import Path
    print("Rows right now:", ", ".join(f"{k} {v:,}" for k, v in counts(args.dsn).items()))
    files, secs = backup(args.dsn, Path(args.out), args.pg_bin, args.sql, args.name)
    for f in files:
        print(f"Backup written: {f}  ({f.stat().st_size / 1e6:.1f} MB)")
    print(f"Done in {secs:.1f}s. Restore with:  python scripts/restore_db.py \"{files[0]}\"")


if __name__ == "__main__":
    main()
