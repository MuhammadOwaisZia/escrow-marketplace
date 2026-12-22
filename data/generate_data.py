"""
Generate realistic test data for the escrow marketplace.

    python data/generate_data.py                       # default size (~450,000 rows)
    python data/generate_data.py --scale 0.25          # smaller, faster
    python data/generate_data.py --dsn "postgresql://postgres:secret@localhost:5432/escrow"

Bulk rows are produced inside PostgreSQL with generate_series (fast, no
round trips). Audit triggers are switched off for the bulk load with the
session setting escrow.bulk_load = 'on'. After that, a small set of named
demo users go through the REAL stored procedures, so the app opens with
jobs in every escrow state and a filled audit log.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
import time

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pgtools import default_dsn  # noqa: E402  (same connection as the app: secrets.toml)

SKILLS = [
    "Python", "SQL", "PostgreSQL", "React", "Node.js", "Django", "Flutter", "UI/UX", "Figma",
    "Data Analysis", "Machine Learning", "DevOps", "AWS", "Docker", "WordPress", "SEO",
    "Copywriting", "Video Editing", "Java", "C#", "PHP", "Laravel", "Kotlin", "Swift",
    "Excel", "Power BI", "Tableau", "Go", "TypeScript", "Shopify",
]
CATEGORIES = ["Web Development", "Mobile Apps", "Design", "Data & AI", "DevOps & Cloud", "Writing", "Marketing"]
FIRST = ["Ali", "Ayesha", "Bilal", "Fatima", "Hamza", "Hira", "Usman", "Zainab", "Omar", "Sana", "Daniyal",
         "Mariam", "Saad", "Iqra", "Faisal", "Noor", "Ahmed", "Mahnoor", "Hassan", "Laiba", "James", "Emma",
         "Lucas", "Sofia", "Arjun", "Priya", "Chen", "Mei", "Diego", "Lena"]
LAST = ["Khan", "Ahmed", "Malik", "Qureshi", "Siddiqui", "Shah", "Raza", "Hussain", "Butt", "Chaudhry",
        "Iqbal", "Sheikh", "Mirza", "Abbasi", "Baig", "Smith", "Garcia", "Mueller", "Rossi", "Kim",
        "Sharma", "Wang", "Silva", "Novak"]
CITIES = [("Karachi", "Pakistan"), ("Lahore", "Pakistan"), ("Islamabad", "Pakistan"), ("Dubai", "UAE"),
          ("London", "UK"), ("Berlin", "Germany"), ("Toronto", "Canada"), ("New York", "USA"),
          ("Singapore", "Singapore"), ("Istanbul", "Turkey")]
TITLE_VERB = ["Build", "Design", "Fix", "Redesign", "Migrate", "Optimise", "Develop", "Automate", "Create", "Audit"]
TITLE_NOUN = ["an admin dashboard", "a REST API", "a landing page", "a mobile app", "an e-commerce store",
              "a data pipeline", "a reporting dashboard", "a brand identity", "an ML model", "a booking system",
              "a CI/CD pipeline", "a chatbot", "a blog with SEO", "a payment integration", "a Power BI report",
              "a database schema", "a product video", "a Shopify theme", "an inventory system", "a web scraper"]


def pg_array(items: list[str]) -> str:
    return "ARRAY[" + ",".join("'" + i.replace("'", "''") + "'" for i in items) + "]"


def run(cur, label: str, sql: str) -> None:
    t = time.perf_counter()
    cur.execute(sql)
    print(f"  {label:<38} {cur.rowcount:>9,} rows  {time.perf_counter() - t:6.2f}s")


def bulk_load(cur, scale: float) -> None:
    n_clients = int(5_000 * scale)
    n_freelancers = int(15_000 * scale)
    n_jobs = int(60_000 * scale)

    skills, cats = pg_array(SKILLS), pg_array(CATEGORIES)
    first, last = pg_array(FIRST), pg_array(LAST)
    cities = pg_array([c for c, _ in CITIES])
    countries = pg_array([k for _, k in CITIES])
    verbs, nouns = pg_array(TITLE_VERB), pg_array(TITLE_NOUN)

    cur.execute("SET LOCAL escrow.bulk_load = 'on'")
    cur.execute("SELECT setseed(0.42)")

    # Helper SQL fragments
    pick = lambda arr: f"({arr})[1 + floor(random() * cardinality({arr}))::int]"  # noqa: E731
    name = f"{pick(first)} || ' ' || {pick(last)}"
    addr = (f"ROW((10 + floor(random()*990))::int || ' Main Street', ({cities})[1 + g % 10], "
            f"({countries})[1 + g % 10], lpad((floor(random()*99999))::int::text, 5, '0'))::address_t")

    run(cur, "clients", f"""
        INSERT INTO client (full_name, email, role, address, wallet_balance, created_at, company_name)
        SELECT {name}, 'client' || g || '@example.com', 'client', {addr},
               round((500 + random() * 20000)::numeric, 2),
               now() - random() * interval '900 days',
               {pick(last)} || ' ' || (ARRAY['Labs','Studio','Tech','Retail','Media','Group'])[1 + g % 6]
        FROM generate_series(1, {n_clients}) g""")

    run(cur, "freelancers", f"""
        INSERT INTO freelancer (full_name, email, role, address, wallet_balance, created_at,
                                hourly_rate, rating, skills, headline)
        SELECT {name}, 'freelancer' || g || '@example.com', 'freelancer', {addr},
               round((random() * 3000)::numeric, 2),
               now() - random() * interval '900 days',
               round((8 + random() * 72)::numeric, 2),
               round((3 + random() * 2)::numeric, 2),
               ARRAY(SELECT DISTINCT {pick(skills)} FROM generate_series(1, 2 + g % 4)),
               (ARRAY['Full-stack developer','UI/UX designer','Data analyst','Mobile developer',
                      'DevOps engineer','Content writer','SEO specialist','ML engineer'])[1 + g % 8]
        FROM generate_series(1, {n_freelancers}) g""")

    cur.execute("SELECT min(user_id), max(user_id) FROM client WHERE email LIKE '%%@example.com'")
    c_lo, c_hi = cur.fetchone()
    cur.execute("SELECT min(user_id), max(user_id) FROM freelancer WHERE email LIKE '%%@example.com'")
    f_lo, f_hi = cur.fetchone()

    # Status mix: 55% completed, 15% in progress, 25% open, 5% cancelled.
    run(cur, "jobs", f"""
        INSERT INTO job (client_id, freelancer_id, title, description, category, required_skills,
                         budget, status, posted_at)
        SELECT {c_lo} + floor(random() * ({c_hi} - {c_lo} + 1))::bigint,
               CASE WHEN r < 0.70 THEN {f_lo} + floor(random() * ({f_hi} - {f_lo} + 1))::bigint END,
               {pick(verbs)} || ' ' || {pick(nouns)},
               'Looking for an experienced professional. Clear milestones, fast feedback.',
               ({cats})[1 + g % {len(CATEGORIES)}],
               ARRAY(SELECT DISTINCT {pick(skills)} FROM generate_series(1, 1 + g % 3)),
               round((50 + random() * random() * 5000)::numeric, 2),
               (CASE WHEN r < 0.55 THEN 'completed' WHEN r < 0.70 THEN 'in_progress'
                     WHEN r < 0.95 THEN 'open' ELSE 'cancelled' END)::job_status,
               CASE WHEN r < 0.70 THEN now() - interval '20 days' - random() * interval '700 days'
                    ELSE now() - random() * interval '60 days' END
        FROM (SELECT g, random() AS r FROM generate_series(1, {n_jobs}) g) s""")

    # Accepted bid for every job that has a freelancer.
    run(cur, "bids (accepted)", """
        INSERT INTO bid (job_id, freelancer_id, amount, message, status, created_at)
        SELECT job_id, freelancer_id, round(budget * (0.8 + random() * 0.3)::numeric, 2),
               'I have done this many times. Happy to share examples.', 'accepted',
               posted_at + random() * interval '3 days'
        FROM job WHERE freelancer_id IS NOT NULL""")

    # 1-5 other bids per job (pending on open jobs, rejected elsewhere).
    run(cur, "bids (other)", f"""
        INSERT INTO bid (job_id, freelancer_id, amount, message, status, created_at)
        SELECT j.job_id, {f_lo} + floor(random() * ({f_hi} - {f_lo} + 1))::bigint,
               round(j.budget * (0.6 + random() * 0.7)::numeric, 2),
               'Interested. I can start this week.',
               CASE WHEN j.status = 'open' THEN 'pending' ELSE 'rejected' END::bid_status,
               j.posted_at + random() * interval '5 days'
        FROM job j, generate_series(1, 1 + (j.job_id % 5)::int) k
        ON CONFLICT (job_id, freelancer_id) DO NOTHING""")

    # 1-3 milestones per hired job, budget split evenly.
    # Completed jobs: 92% released / 8% refunded. In-progress jobs: a mix of every state.
    run(cur, "milestones", """
        INSERT INTO milestone (job_id, title, amount, due_date, status, work_note,
                               created_at, funded_at, submitted_at, closed_at)
        SELECT job_id, 'Milestone ' || k, amount, (t0 + interval '14 days' * k)::date, st,
               CASE WHEN st IN ('submitted','released','disputed') THEN 'Delivered, see the attached link.' END,
               t0,
               CASE WHEN st <> 'pending' THEN t0 + interval '1 day' END,
               CASE WHEN st IN ('submitted','released','disputed') THEN t0 + interval '1 day' * (2 + 10 * random()) END,
               CASE WHEN st IN ('released','refunded') THEN t0 + interval '1 day' * (13 + 3 * random()) END
        FROM (
            SELECT j.job_id, k, round(j.budget / n, 2) AS amount,
                   j.posted_at + interval '3 days' + interval '14 days' * (k - 1) AS t0,
                   (CASE
                      WHEN j.status = 'completed' THEN CASE WHEN random() < 0.92 THEN 'released' ELSE 'refunded' END
                      ELSE (ARRAY['released','funded','submitted','submitted','pending','disputed'])[1 + floor(random()*6)::int]
                    END)::milestone_status AS st
            FROM job j, LATERAL (SELECT 1 + (j.job_id % 3)::int AS n) nn, generate_series(1, nn.n) k
            WHERE j.freelancer_id IS NOT NULL
        ) s""")
    # Keep in-progress timestamps in the past even when the job is recent.
    cur.execute("""UPDATE milestone SET created_at   = least(created_at,   now() - interval '3 hours'),
                                        funded_at    = least(funded_at,    now() - interval '2 hours'),
                                        submitted_at = least(submitted_at, now() - interval '1 hour'),
                                        closed_at    = least(closed_at,    now() - interval '1 hour')
                   WHERE created_at > now() - interval '3 hours' OR funded_at > now() - interval '2 hours'
                      OR submitted_at > now() - interval '1 hour' OR closed_at > now() - interval '1 hour'""")

    run(cur, "deposits", """
        INSERT INTO deposit (milestone_id, amount, created_at, client_id)
        SELECT m.milestone_id, m.amount, m.funded_at, j.client_id
        FROM milestone m JOIN job j USING (job_id) WHERE m.status <> 'pending'""")
    run(cur, "releases", """
        INSERT INTO release_payment (milestone_id, amount, created_at, freelancer_id, approved_by, approved_at)
        SELECT m.milestone_id, m.amount, m.closed_at, j.freelancer_id, j.client_id, m.closed_at
        FROM milestone m JOIN job j USING (job_id) WHERE m.status = 'released'""")
    run(cur, "refunds", """
        INSERT INTO refund (milestone_id, amount, created_at, client_id, reason)
        SELECT m.milestone_id, m.amount, m.closed_at, j.client_id, 'Project cancelled before delivery'
        FROM milestone m JOIN job j USING (job_id) WHERE m.status = 'refunded'""")
    run(cur, "disputes", """
        INSERT INTO dispute (milestone_id, raised_by, arbitrator_id, reason, evidence, opened_at)
        SELECT m.milestone_id, j.client_id,
               -- historical disputes go to Hamza and Zoya; Sara starts with an empty queue
               (SELECT array_agg(user_id ORDER BY user_id) FROM ONLY users
                 WHERE role = 'arbitrator' AND email <> 'sara@escrow.demo')[1 + (m.milestone_id % 2)::int],
               'Delivered work does not match the brief.', ARRAY['brief.pdf', 'delivery.zip'],
               least(m.submitted_at + interval '1 day', now() - interval '30 minutes')
        FROM milestone m JOIN job j USING (job_id) WHERE m.status = 'disputed'""")
    run(cur, "client.jobs_posted", """
        UPDATE client c SET jobs_posted = s.n
        FROM (SELECT client_id, count(*) n FROM job GROUP BY client_id) s WHERE s.client_id = c.user_id""")


def create_staff_and_demo_users(cur) -> dict[str, int]:
    """Named users that appear in the app's sign-in menu."""
    ids: dict[str, int] = {}
    cur.execute("SET LOCAL escrow.bulk_load = 'on'")
    staff = [("admin", "Platform Admin", "admin@escrow.demo", "admin"),
             ("sara", "Sara Malik", "sara@escrow.demo", "arbitrator"),
             ("hamza", "Hamza Qureshi", "hamza@escrow.demo", "arbitrator"),
             ("zoya", "Zoya Raza", "zoya@escrow.demo", "arbitrator")]
    for key, n, e, r in staff:
        cur.execute("""INSERT INTO users (full_name, email, role, address)
                       VALUES (%s, %s, %s, ROW('1 Escrow Plaza','Karachi','Pakistan','75500'))
                       RETURNING user_id""", (n, e, r))
        ids[key] = cur.fetchone()[0]

    clients = [("owais", "Muhammad Owais Zia", "owais@escrow.demo", "Nimbus Labs", 25000),
               ("munis", "Syed Munis Ahmed", "munis@escrow.demo", "Indus Retail", 12000)]
    for key, n, e, co, bal in clients:
        cur.execute("""INSERT INTO client (full_name, email, role, address, wallet_balance, company_name)
                       VALUES (%s, %s, 'client', ROW('22 Clifton Block 5','Karachi','Pakistan','75600'), %s, %s)
                       RETURNING user_id""", (n, e, bal, co))
        ids[key] = cur.fetchone()[0]

    freelancers = [("darwaish", "Muhammad Darwaish Khan", "darwaish@escrow.demo", 35, 4.9, ["Python", "PostgreSQL", "Django", "React"], "Full-stack developer"),
                   ("hira", "Hira Siddiqui", "hira@escrow.demo", 28, 4.8, ["UI/UX", "Figma", "Shopify"], "Product designer"),
                   ("daniyal", "Daniyal Shah", "daniyal@escrow.demo", 40, 4.7, ["Python", "SQL", "Power BI", "Machine Learning"], "Data engineer")]
    for key, n, e, rate, rating, sk, head in freelancers:
        cur.execute("""INSERT INTO freelancer (full_name, email, role, address, wallet_balance,
                                               hourly_rate, rating, skills, headline)
                       VALUES (%s, %s, 'freelancer', ROW('9 Gulberg III','Lahore','Pakistan','54660'), 0, %s, %s, %s, %s)
                       RETURNING user_id""", (n, e, rate, rating, sk, head))
        ids[key] = cur.fetchone()[0]
    return ids


def call(cur, sql: str, params) -> int | None:
    cur.execute(sql, params)
    row = cur.fetchone() if cur.description else None
    return row[0] if row else None


def demo_story(cur, u: dict[str, int]) -> None:
    """Run the demo users through the real procedures (audit log fills up)."""
    a, o, b, h, d = u["owais"], u["munis"], u["darwaish"], u["hira"], u["daniyal"]

    # 1. Finished job: Owais hires Darwaish, both milestones released.
    j1 = call(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
              (a, "Build an analytics dashboard for Nimbus", "Django + PostgreSQL dashboard with charts and CSV export.",
               ["Python", "Django", "PostgreSQL"], 1800, "Web Development"))
    b1 = call(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (b, j1, 1700, "Built 12 dashboards like this. Two milestones, done in 3 weeks."))
    call(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (d, j1, 1900, "Data engineer, can add forecasting too."))
    call(cur, "CALL sp_accept_bid(%s,%s)", (a, b1))
    for title, amt in [("Data model and API", 800), ("Dashboard UI and export", 900)]:
        m = call(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date + 14,NULL)", (a, j1, title, amt))
        call(cur, "CALL sp_fund_milestone(%s,%s)", (a, m))
        call(cur, "CALL sp_submit_work(%s,%s,%s)", (b, m, "Deployed to staging, credentials in the brief."))
        call(cur, "CALL sp_release_milestone(%s,%s)", (a, m))

    # 2. Live job: Owais + Darwaish, milestones in every state.
    j2 = call(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
              (a, "Escrow payment API for mobile app", "Secure REST API with PostgreSQL stored procedures.",
               ["Python", "PostgreSQL", "Docker"], 3000, "Web Development"))
    b2 = call(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (b, j2, 2900, "I will design it around row locks and audit triggers."))
    call(cur, "CALL sp_accept_bid(%s,%s)", (a, b2))
    m1 = call(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date + 7,NULL)", (a, j2, "Schema and procedures", 1000))
    m2 = call(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date + 14,NULL)", (a, j2, "REST endpoints", 1000))
    call(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date + 21,NULL)", (a, j2, "Load test and handover", 900))
    call(cur, "CALL sp_fund_milestone(%s,%s)", (a, m1))
    call(cur, "CALL sp_submit_work(%s,%s,%s)", (b, m1, "Schema, 9 procedures and tests pushed to the repo."))
    call(cur, "CALL sp_fund_milestone(%s,%s)", (a, m2))

    # 3. Open job with bids waiting for Owais.
    j3 = call(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
              (a, "Design a brand identity and landing page", "Logo, colour system and a one-page site in Figma.",
               ["UI/UX", "Figma"], 1200, "Design"))
    call(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (h, j3, 1100, "Portfolio: 40+ brand systems. Three concepts in week one."))
    call(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (b, j3, 1250, "I can build the landing page in React as well."))

    # 4. Munis + Hira: work submitted, Munis disputes it.
    j4 = call(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
              (o, "Shopify theme for Indus Retail", "Custom Shopify theme with a faster checkout.",
               ["Shopify", "UI/UX"], 1500, "Design"))
    b4 = call(cur, "CALL sp_place_bid(%s,%s,%s,%s,NULL)", (h, j4, 1500, "Shopify partner, 4 years."))
    call(cur, "CALL sp_accept_bid(%s,%s)", (o, b4))
    m4 = call(cur, "CALL sp_add_milestone(%s,%s,%s,%s,current_date + 10,NULL)", (o, j4, "Theme build", 1500))
    call(cur, "CALL sp_fund_milestone(%s,%s)", (o, m4))
    call(cur, "CALL sp_submit_work(%s,%s,%s)", (h, m4, "Theme uploaded as a draft in the store."))
    call(cur, "CALL sp_open_dispute(%s,%s,%s,%s,NULL)",
         (o, m4, "Checkout is not faster and the mobile layout is broken.", ["screenshot-mobile.png", "pagespeed.pdf"]))

    # 5. Munis has an open job Daniyal can bid on.
    call(cur, "CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
         (o, "Sales forecasting model in Power BI", "Monthly forecast from 3 years of sales data.",
          ["Power BI", "Python", "Machine Learning"], 900, "Data & AI"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=default_dsn())
    ap.add_argument("--scale", type=float, default=1.0, help="1.0 = about 450,000 rows")
    args = ap.parse_args()

    conn = psycopg2.connect(args.dsn)
    cur = conn.cursor()
    cur.execute("SET search_path = escrow, public")
    cur.execute("SELECT count(*) FROM job")
    if cur.fetchone()[0]:
        raise SystemExit("The escrow schema already has data. Re-run sql/01_schema.sql ... 05 first, or use scripts/setup_db.py.")

    t0 = time.perf_counter()
    print("Creating staff and demo users ...")
    users = create_staff_and_demo_users(cur)
    print("Bulk loading (audit triggers off) ...")
    bulk_load(cur, args.scale)
    conn.commit()

    print("Running the demo story through the stored procedures ...")
    cur.execute("SET search_path = escrow, public")
    demo_story(cur, users)
    conn.commit()

    cur.execute("""SELECT (SELECT count(*) FROM users) + (SELECT count(*) FROM job) + (SELECT count(*) FROM bid)
                        + (SELECT count(*) FROM milestone) + (SELECT count(*) FROM payment)
                        + (SELECT count(*) FROM dispute) + (SELECT count(*) FROM audit_log)""")
    print(f"Done: {cur.fetchone()[0]:,} rows in {time.perf_counter() - t0:.1f}s")
    conn.close()


if __name__ == "__main__":
    main()
