"""
Build the whole database in one command:

    python scripts/setup_db.py --dsn "postgresql://postgres:YOUR_PASSWORD@localhost:5432/escrow"

1. Creates the database if it does not exist.
2. Runs sql/01_schema.sql ... sql/05_views_roles.sql   (drops and re-creates schema "escrow").
3. Generates the data (data/generate_data.py).
4. Runs sql/06_indexes.sql (indexes + statistics + ANALYZE).

You can also do every step by hand in pgAdmin's Query Tool, in the same order.
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
import time
from pathlib import Path

import psycopg2
from psycopg2.extensions import make_dsn, parse_dsn

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pgtools import default_dsn, describe_dsn_source, safe_dsn  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def ensure_database(dsn: str) -> None:
    params = parse_dsn(dsn)
    name = params.get("dbname", "escrow")
    admin = make_dsn(dsn, dbname="postgres")
    conn = psycopg2.connect(admin)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
    if not cur.fetchone():
        cur.execute(f'CREATE DATABASE "{name}"')
        print(f"Created database {name}")
    conn.close()


def run_sql(conn, path: Path) -> None:
    t = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(path.read_text(encoding="utf-8"))
    conn.commit()
    print(f"  {path.name:<24} ok  ({time.perf_counter() - t:.1f}s)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=None, help="connection string; default: the same one the app uses (secrets.toml)")
    ap.add_argument("--scale", type=float, default=1.0, help="data size, 1.0 = about 540,000 rows")
    args = ap.parse_args()
    if args.dsn is None:
        args.dsn = default_dsn()
        print(f"Connection from {describe_dsn_source()}: {safe_dsn(args.dsn)}")

    try:
        ensure_database(args.dsn)
    except psycopg2.OperationalError as e:
        msg = str(e).strip().splitlines()[-1]
        raise SystemExit(f"\nCould not connect to PostgreSQL: {msg}\n"
                         "Check the password in app\\.streamlit\\secrets.toml, or pass it directly:\n"
                         '  python scripts\\setup_db.py --dsn "postgresql://postgres:YOUR_PASSWORD@localhost:5432/escrow"')
    conn = psycopg2.connect(args.dsn)
    print("Schema, procedures, triggers, jobs, views and roles:")
    for name in ("01_schema.sql", "02_procedures.sql", "03_triggers.sql", "04_jobs.sql", "05_views_roles.sql"):
        run_sql(conn, ROOT / "sql" / name)
    conn.close()

    print("Data:")
    spec = importlib.util.spec_from_file_location("generate_data", ROOT / "data" / "generate_data.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    sys.argv = ["generate_data.py", "--dsn", args.dsn, "--scale", str(args.scale)]
    gen.main()

    print("Indexes and statistics:")
    conn = psycopg2.connect(args.dsn)
    run_sql(conn, ROOT / "sql" / "06_indexes.sql")
    conn.close()
    print("\nAll set. Start the app with:  streamlit run app/app.py")


if __name__ == "__main__":
    main()
