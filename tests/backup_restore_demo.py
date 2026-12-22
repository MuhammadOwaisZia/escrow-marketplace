"""
Backup and recovery demo: "the instructor deletes things, we recover them".

    python tests/backup_restore_demo.py

1. Takes a backup (backups/demo_before_damage.dump).
2. Damages the database the way someone might by accident:
     - DROP TABLE release_payment   (every payment made to freelancers)
     - DROP PROCEDURE sp_fund_milestone
     - TRUNCATE dispute and bid      (all disputes and proposals deleted)
3. Shows that the app's data is now broken.
4. Restores from the backup and checks that every row count matches and
   escrow integrity is clean.
"""
import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import backup_db  # noqa: E402
import restore_db  # noqa: E402
from pgtools import default_dsn  # noqa: E402


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=default_dsn())
    ap.add_argument("--pg-bin")
    args = ap.parse_args()

    before = backup_db.counts(args.dsn)
    print("[1] Before:", ", ".join(f"{k} {v:,}" for k, v in before.items()))
    files, secs = backup_db.backup(args.dsn, ROOT / "backups", args.pg_bin, name="demo_before_damage")
    print(f"    Backup: {files[0]} ({files[0].stat().st_size / 1e6:.1f} MB, {secs:.1f}s)")

    print("[2] Damage:")
    conn = psycopg2.connect(args.dsn, options="-c search_path=escrow,public")
    conn.autocommit = True
    cur = conn.cursor()
    for sql in ("DROP TABLE release_payment CASCADE",
                "DROP PROCEDURE sp_fund_milestone",
                "TRUNCATE dispute, bid"):
        cur.execute(sql)
        print(f"    {sql}")
    cur.execute("SELECT count(*) FROM payment")
    print(f"    payments left: {cur.fetchone()[0]:,} (was {before['payment']:,})")
    try:
        cur.execute("CALL sp_fund_milestone(1, 1)")
    except psycopg2.Error as e:
        print(f"    funding a milestone now fails: {e.pgerror.splitlines()[0]}")
    conn.close()

    print("[3] Restore:")
    secs = restore_db.restore(args.dsn, files[0], args.pg_bin)
    after, bad = restore_db.verify(args.dsn)
    print("[4] After: ", ", ".join(f"{k} {v:,}" for k, v in after.items()))
    ok = after == before and bad == 0
    print(f"    escrow integrity problems: {bad}")
    print(f"    RESULT: {'PASS, everything recovered' if ok else 'FAIL'} ({secs:.1f}s)")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
