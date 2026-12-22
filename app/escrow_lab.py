"""
Database experiments shared by the Streamlit "DB Lab" page and the test
scripts in tests/. No Streamlit imports here, so it runs from the command line.
"""
from __future__ import annotations

import re
import statistics
import threading
import time
from dataclasses import dataclass, field

import psycopg2
import psycopg2.errors
import psycopg2.extensions

SEARCH_PATH = "-c search_path=escrow,public"


def connect(dsn: str, autocommit: bool = True):
    conn = psycopg2.connect(dsn, options=SEARCH_PATH)
    conn.autocommit = autocommit
    return conn


def _scalar(cur, sql: str, params=None):
    cur.execute(sql, params)
    row = cur.fetchone()
    return row[0] if row else None


# ---------------------------------------------------------------------------
# 1. Fifty parallel releases on one milestone
# ---------------------------------------------------------------------------
@dataclass
class ReleaseResult:
    milestone_id: int
    amount: float
    attempts: int
    succeeded: int = 0
    blocked: int = 0
    other_errors: list[str] = field(default_factory=list)
    release_rows: int = 0
    wallet_delta: float = 0.0
    audit_rows: int = 0
    seconds: float = 0.0
    timeline: list[tuple[int, float, str]] = field(default_factory=list)  # (worker, ms, outcome)

    @property
    def passed(self) -> bool:
        return (self.succeeded == 1 and self.release_rows == 1
                and abs(self.wallet_delta - self.amount) < 0.005 and not self.other_errors)


def _prepare_submitted_milestone(dsn: str, amount: float = 250.0) -> tuple[int, int, int]:
    """Create a fresh job -> bid -> accept -> milestone -> fund -> submit using the procedures."""
    conn = connect(dsn)
    cur = conn.cursor()
    client = _scalar(cur, "SELECT user_id FROM client WHERE email = 'client1@example.com'") \
        or _scalar(cur, "SELECT min(user_id) FROM client")
    freelancer = _scalar(cur, "SELECT user_id FROM freelancer WHERE email = 'freelancer1@example.com'") \
        or _scalar(cur, "SELECT min(user_id) FROM freelancer")
    cur.execute("CALL sp_top_up(%s, %s)", (client, amount))
    job = _scalar(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
                  (client, "Concurrency test job", "Created by the 50-parallel-release test.",
                   ["SQL"], amount, "Data & AI"))
    bid = _scalar(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (freelancer, job, amount, "Test bid"))
    cur.execute("CALL sp_accept_bid(%s,%s)", (client, bid))
    ms = _scalar(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date,NULL)",
                 (client, job, "Parallel release target", amount))
    cur.execute("CALL sp_fund_milestone(%s,%s)", (client, ms))
    cur.execute("CALL sp_submit_work(%s,%s,%s)", (freelancer, ms, "Done"))
    conn.close()
    return client, freelancer, ms


def run_parallel_release(dsn: str, workers: int = 50, amount: float = 250.0) -> ReleaseResult:
    client, freelancer, ms = _prepare_submitted_milestone(dsn, amount)
    check = connect(dsn).cursor()
    before = float(_scalar(check, "SELECT wallet_balance FROM freelancer WHERE user_id = %s", (freelancer,)))

    # Open every connection first, then release them all at the same instant.
    conns = [connect(dsn) for _ in range(workers)]
    gate = threading.Barrier(workers)
    res = ReleaseResult(milestone_id=ms, amount=amount, attempts=workers)
    lock = threading.Lock()
    t_start = [0.0]

    def worker(i: int) -> None:
        cur = conns[i].cursor()
        gate.wait()
        if i == 0:
            t_start[0] = time.perf_counter()
        t0 = time.perf_counter()
        try:
            cur.execute("CALL sp_release_milestone(%s, %s)", (client, ms))
            outcome = "released"
        except psycopg2.Error as e:          # noqa: PERF203
            outcome = "blocked" if e.pgcode == "P0002" else f"error: {e.pgerror or e}"
        ms_taken = (time.perf_counter() - t0) * 1000
        with lock:
            res.timeline.append((i + 1, ms_taken, outcome))
            if outcome == "released":
                res.succeeded += 1
            elif outcome == "blocked":
                res.blocked += 1
            else:
                res.other_errors.append(outcome)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    res.seconds = time.perf_counter() - t0
    for c in conns:
        c.close()

    res.release_rows = _scalar(check, "SELECT count(*) FROM release_payment WHERE milestone_id = %s", (ms,))
    after = float(_scalar(check, "SELECT wallet_balance FROM freelancer WHERE user_id = %s", (freelancer,)))
    res.wallet_delta = round(after - before, 2)
    res.audit_rows = _scalar(check, """SELECT count(*) FROM audit_log
                                       WHERE (table_name = 'release_payment' AND new_value->>'milestone_id' = %s)
                                          OR (table_name = 'milestone' AND record_id = %s AND new_value->>'status' = 'released')""",
                             (str(ms), ms))
    res.timeline.sort(key=lambda r: r[1])
    check.connection.close()
    return res


# ---------------------------------------------------------------------------
# 2. Deadlock: two transfers that lock two wallets in opposite order
# ---------------------------------------------------------------------------
def run_deadlock_demo(dsn: str) -> list[str]:
    """Shows PostgreSQL detecting a deadlock and the retry that fixes it.
    The real procedures never deadlock because they lock in a fixed order."""
    log: list[str] = []
    setup = connect(dsn).cursor()
    a = _scalar(setup, "SELECT user_id FROM client WHERE email = 'client1@example.com'")
    b = _scalar(setup, "SELECT user_id FROM client WHERE email = 'client2@example.com'")
    setup.connection.close()
    gate = threading.Barrier(2)
    lock = threading.Lock()

    def say(msg: str) -> None:
        with lock:
            log.append(msg)

    def tx(name: str, first: int, second: int, attempt: int = 1) -> None:
        conn = connect(dsn, autocommit=False)
        cur = conn.cursor()
        try:
            cur.execute("SET LOCAL deadlock_timeout = '200ms'")
            cur.execute("UPDATE client SET wallet_balance = wallet_balance + 0 WHERE user_id = %s", (first,))
            say(f"{name}: locked wallet {first}")
            if attempt == 1:
                gate.wait()
            time.sleep(0.3)
            say(f"{name}: wants wallet {second} ...")
            cur.execute("UPDATE client SET wallet_balance = wallet_balance + 0 WHERE user_id = %s", (second,))
            conn.commit()
            say(f"{name}: COMMIT (attempt {attempt})")
        except psycopg2.errors.DeadlockDetected as e:
            conn.rollback()
            say(f"{name}: ERROR 40P01 {e.pgerror.splitlines()[0].replace('ERROR:  ', '')} -> rolled back")
            say(f"{name}: retrying in the safe order (lowest wallet id first)")
            lo, hi = sorted((first, second))
            tx(name, lo, hi, attempt + 1)
        finally:
            conn.close()

    t1 = threading.Thread(target=tx, args=("T1", a, b))
    t2 = threading.Thread(target=tx, args=("T2", b, a))
    t1.start(); t2.start(); t1.join(); t2.join()  # noqa: E702
    return log


# ---------------------------------------------------------------------------
# 3. MVCC: a REPEATABLE READ snapshot does not see a concurrent commit
# ---------------------------------------------------------------------------
def run_mvcc_demo(dsn: str) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    reader = connect(dsn, autocommit=False)
    writer = connect(dsn)
    r, w = reader.cursor(), writer.cursor()
    uid = _scalar(w, "SELECT user_id FROM client WHERE email = 'client2@example.com'")

    r.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    r.execute("SELECT wallet_balance, xmin FROM client WHERE user_id = %s", (uid,))
    bal, xmin = r.fetchone()
    rows.append(("Reader", "BEGIN REPEATABLE READ; read wallet", f"{bal} (row version xmin={xmin})"))

    w.execute("CALL sp_top_up(%s, 100)", (uid,))
    w.execute("SELECT wallet_balance, xmin FROM client WHERE user_id = %s", (uid,))
    bal2, xmin2 = w.fetchone()
    rows.append(("Writer", "top up +100 and COMMIT", f"{bal2} (new row version xmin={xmin2})"))

    r.execute("SELECT wallet_balance, xmin FROM client WHERE user_id = %s", (uid,))
    bal3, xmin3 = r.fetchone()
    rows.append(("Reader", "read again, same transaction", f"{bal3} (still sees xmin={xmin3})"))
    reader.commit()

    r.execute("SELECT wallet_balance FROM client WHERE user_id = %s", (uid,))
    rows.append(("Reader", "new transaction", f"{r.fetchone()[0]} (now sees the commit)"))
    reader.commit()
    reader.close(); writer.close()  # noqa: E702
    return rows


# ---------------------------------------------------------------------------
# 4. The three tuned queries (used by tests/benchmark_queries.py and the app)
# ---------------------------------------------------------------------------
QUERIES: dict[str, dict[str, str]] = {
    "Job search": {
        "about": "Open jobs needing Python whose title mentions 'dashboard', newest first.",
        "before": """SELECT job_id, title, budget, posted_at FROM job
WHERE status = 'open' AND required_skills @> ARRAY['Python'] AND title ILIKE '%dashboard%'
ORDER BY posted_at DESC LIMIT 20""",
        "after": """SELECT job_id, title, budget, posted_at FROM job
WHERE status = 'open' AND required_skills @> ARRAY['Python'] AND title ILIKE '%dashboard%'
ORDER BY posted_at DESC LIMIT 20""",
        "fix": "GIN index on required_skills, trigram GIN index on title, partial B-tree on open jobs.",
    },
    "Payment history": {
        "about": "Last 50 money movements of the busiest freelancer.",
        "before": """SELECT * FROM v_payment_history
WHERE party_id = :party      -- the busiest freelancer, filled in before running
ORDER BY created_at DESC LIMIT 50""",
        "after": """SELECT * FROM v_payment_history
WHERE party_id = :party      -- the busiest freelancer, filled in before running
ORDER BY created_at DESC LIMIT 50""",
        "fix": "Composite B-tree indexes (party, created_at DESC) on each payment child table.",
    },
    "Top freelancers": {
        "about": "Top 10 freelancers by earnings in the last 12 months.",
        "before": """SELECT f.user_id, f.full_name, sum(p.amount) AS earned
FROM payment p
JOIN milestone m  ON m.milestone_id = p.milestone_id
JOIN job j        ON j.job_id = m.job_id
JOIN freelancer f ON f.user_id = j.freelancer_id
WHERE p.tableoid = 'release_payment'::regclass
  AND p.created_at > now() - interval '12 months'
GROUP BY f.user_id, f.full_name
ORDER BY earned DESC LIMIT 10""",
        "after": """SELECT f.user_id, f.full_name, t.earned
FROM (SELECT freelancer_id, sum(amount) AS earned
      FROM release_payment
      WHERE created_at > now() - interval '12 months'
      GROUP BY freelancer_id
      ORDER BY earned DESC LIMIT 10) t
JOIN freelancer f ON f.user_id = t.freelancer_id
ORDER BY t.earned DESC""",
        "fix": "Rewritten to aggregate the release_payment child directly (no join through the whole "
               "payment hierarchy), then join only 10 rows; covering index on (created_at) INCLUDE (freelancer_id, amount).",
    },
}

TUNING_INDEXES = ["ix_job_open_posted", "ix_job_skills_gin", "ix_job_title_trgm", "ix_deposit_client",
                  "ix_release_freelancer", "ix_refund_client", "ix_release_created", "ix_job_freelancer",
                  "ix_milestone_job"]


def explain(dsn: str, sql: str, runs: int = 5) -> tuple[float, str]:
    """Median execution time (ms) over `runs` EXPLAIN ANALYZE runs, plus the last plan."""
    conn = connect(dsn)
    cur = conn.cursor()
    if ":party" in sql:
        party = _scalar(cur, "SELECT freelancer_id FROM release_payment GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1")
        sql = sql.replace(":party", str(party))
    times, plan = [], ""
    for _ in range(runs):
        cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql)
        plan = "\n".join(r[0] for r in cur.fetchall())
        m = re.search(r"Execution Time: ([\d.]+) ms", plan)
        times.append(float(m.group(1)))
    conn.close()
    return statistics.median(times), plan


def explain_without_indexes(dsn: str, sql: str, runs: int = 3) -> tuple[float, str]:
    """Same as explain(), but inside a transaction that first DROPs the tuning indexes and
    is then ROLLED BACK. DDL is transactional in PostgreSQL, so the indexes come straight back."""
    conn = connect(dsn, autocommit=False)
    cur = conn.cursor()
    try:
        cur.execute("SET LOCAL lock_timeout = '3s'")
        for ix in TUNING_INDEXES:
            cur.execute(f"DROP INDEX IF EXISTS escrow.{ix}")
        if ":party" in sql:
            party = _scalar(cur, "SELECT freelancer_id FROM release_payment GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1")
            sql = sql.replace(":party", str(party))
        times, plan = [], ""
        for _ in range(runs):
            cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql)
            plan = "\n".join(r[0] for r in cur.fetchall())
            times.append(float(re.search(r"Execution Time: ([\d.]+) ms", plan).group(1)))
        return statistics.median(times), plan
    finally:
        conn.rollback()
        conn.close()
