"""
Objective 3: crash recovery.  Committed payments survive, uncommitted ones disappear.

Run it against a PRACTICE server (the proposal uses port 5433), never your main one:

  Windows (Command Prompt):
    python tests\\crash_recovery.py --dsn "postgresql://postgres:secret@localhost:5433/escrow" ^
        --pg-ctl "C:\\Program Files\\PostgreSQL\\18\\bin\\pg_ctl.exe" ^
        --pgdata "C:\\pg_practice\\data" --logfile "C:\\pg_practice\\server.log"

  Linux / macOS:
    python tests/crash_recovery.py --dsn "postgresql://postgres@localhost:5433/escrow" \\
        --pg-ctl /usr/lib/postgresql/18/bin/pg_ctl --pgdata ~/pg_practice/data --logfile ~/pg_practice/server.log

What it does
  1. CHECKPOINT, then commits 5 escrow operations (post job + fund milestone).
     They are written to the WAL but NOT to the data files yet.
  2. Opens a transaction that funds one more milestone and tops up a wallet, and does NOT commit.
  3. Kills the server with  pg_ctl stop -m immediate  (no shutdown checkpoint: a crash).
  4. Starts the server again. PostgreSQL replays the WAL from the last checkpoint ("redo").
  5. Checks: the 5 committed operations are there, the uncommitted one is not,
     and prints the recovery lines from the server log.
"""
from __future__ import annotations

import os
import subprocess
import time
import uuid

import psycopg2
from _common import parser

import escrow_lab


def scalar(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def main() -> None:
    ap = parser(__doc__)
    ap.add_argument("--pg-ctl", required=True, help="path to pg_ctl")
    ap.add_argument("--pgdata", required=True, help="data directory of the practice server")
    ap.add_argument("--logfile", required=True, help="server log file to start with and to read")
    ap.add_argument("--pg-options", default="", help='extra server options for the restart, e.g. "-p 5433"')
    args = ap.parse_args()
    tag = "CRASH-" + uuid.uuid4().hex[:6]

    conn = escrow_lab.connect(args.dsn)
    cur = conn.cursor()
    client = scalar(cur, "SELECT user_id FROM client WHERE email = 'client3@example.com'")
    cur.execute("CALL sp_top_up(%s, 5000)", (client,))
    cur.execute("CHECKPOINT")
    print(f"[1] CHECKPOINT done. Run tag: {tag}")

    committed = []
    for i in range(1, 6):
        job = scalar(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
                     (client, f"{tag} committed #{i}", "crash test", ["SQL"], 100, "Data & AI"))
        ms = scalar(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date,NULL)", (client, job, "m", 100))
        cur.execute("CALL sp_fund_milestone(%s,%s)", (client, ms))
        committed.append(ms)
    balance_committed = float(scalar(cur, "SELECT wallet_balance FROM client WHERE user_id = %s", (client,)))
    print(f"    committed 5 funded milestones {committed}; wallet = {balance_committed:.2f}")

    # An unfinished transaction at the moment of the crash.
    open_tx = escrow_lab.connect(args.dsn, autocommit=False)
    oc = open_tx.cursor()
    job = scalar(oc, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
                 (client, f"{tag} UNCOMMITTED", "crash test", ["SQL"], 100, "Data & AI"))
    ms = scalar(oc, "CALL sp_add_milestone(%s,%s,%s,%s,current_date,NULL)", (client, job, "m", 100))
    oc.execute("CALL sp_fund_milestone(%s,%s)", (client, ms))
    oc.execute("CALL sp_top_up(%s, 999999)", (client,))
    print(f"[2] open transaction funded milestone {ms} and added 999,999 to the wallet (not committed)")

    log_offset = os.path.getsize(args.logfile) if os.path.exists(args.logfile) else 0
    print("[3] CRASH: pg_ctl stop -m immediate")
    subprocess.run([args.pg_ctl, "stop", "-D", args.pgdata, "-m", "immediate"], check=True)
    for c in (open_tx, conn):
        try:
            c.close()
        except psycopg2.Error:
            pass

    time.sleep(1)
    print("[4] restarting the server ...")
    subprocess.run([args.pg_ctl, "start", "-D", args.pgdata, "-l", args.logfile, "-w"] + (["-o", args.pg_options] if args.pg_options else []), check=True)

    conn = escrow_lab.connect(args.dsn)
    cur = conn.cursor()
    n_committed = scalar(cur, "SELECT count(*) FROM job WHERE title LIKE %s", (f"{tag} committed%",))
    n_deposits = scalar(cur, "SELECT count(*) FROM deposit WHERE milestone_id = ANY(%s)", (committed,))
    n_uncommitted = scalar(cur, "SELECT count(*) FROM job WHERE title = %s", (f"{tag} UNCOMMITTED",))
    balance = float(scalar(cur, "SELECT wallet_balance FROM client WHERE user_id = %s", (client,)))
    integrity = scalar(cur, "SELECT count(*) FROM fn_escrow_integrity()")
    conn.close()

    ok = n_committed == 5 and n_deposits == 5 and n_uncommitted == 0 and abs(balance - balance_committed) < 0.005 and integrity == 0
    print("[5] after recovery")
    print(f"    committed jobs found      : {n_committed} / 5")
    print(f"    committed deposits found  : {n_deposits} / 5")
    print(f"    uncommitted job found     : {n_uncommitted} (should be 0)")
    print(f"    wallet balance            : {balance:.2f} (expected {balance_committed:.2f})")
    print(f"    escrow integrity problems : {integrity}")
    print(f"    RESULT                    : {'PASS' if ok else 'FAIL'}")

    print("\nServer log (recovery lines):")
    with open(args.logfile, encoding="utf-8", errors="replace") as f:
        f.seek(log_offset)
        lines = f.readlines()
    keys = ("not properly shut down", "automatic recovery", "redo", "checkpoint", "ready to accept")
    for line in lines:
        if any(k in line.lower() for k in keys):
            print("    " + line.rstrip())
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
