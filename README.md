# EscrowHub: Freelancer Marketplace with Escrow Payments

A safe-payment database system in PostgreSQL, built for **CSC333 Advanced Database Management Systems Lab** (Iqra University).

Clients post jobs, hire freelancers and put money into **escrow**. The money moves to the freelancer only when the client approves the work, or back to the client on a refund, or wherever an arbitrator decides in a dispute. The database, not trust, guarantees that money cannot be released twice, lost in a crash, or changed without a trace.

All business logic lives in **PL/pgSQL stored procedures**. The Streamlit app is a thin front end that only reads views and `CALL`s procedures.

![Overview](docs/screenshots/01_overview.png)

| Client: fund and release milestones | Freelancer: find work |
|---|---|
| ![Client](docs/screenshots/02_client_jobs.png) | ![Job board](docs/screenshots/03_job_board.png) |
| **Arbitrator: resolve disputes** | **DB Lab: 50 parallel releases → exactly 1** |
| ![Disputes](docs/screenshots/04_disputes.png) | ![DB Lab](docs/screenshots/06_db_lab.png) |

## Results against the proposal objectives

| Objective | Result | How to reproduce |
|---|---|---|
| Object-relational schema with 100,000+ rows | Inheritance (`users → client, freelancer`, `payment → deposit, release_payment, refund`), composite type `address_t`, arrays (`skills`, `required_skills`, `evidence`). **≈540,000 rows** generated in about 6 s | `python scripts/setup_db.py` |
| 50 parallel releases → exactly one release, every money movement logged | **PASS**: 1 release, 49 blocked, wallet changed once, 2 audit rows | `python tests/concurrency_release.py` or DB Lab page |
| Crash recovery | **PASS**: 5/5 committed payments survive `pg_ctl stop -m immediate`, the uncommitted one disappears, log shows `redo starts at …` | `python tests/crash_recovery.py …` (see below) |
| Faster key queries, proven with EXPLAIN ANALYZE | Job search **≈6×**, payment history **≈175×**, top freelancers **≈4.5×** (median of 5 runs) | `python tests/benchmark_queries.py` → [docs/benchmark_results.md](docs/benchmark_results.md) |

## Quick start (Windows, PostgreSQL 18, VS Code)

1. **Install** PostgreSQL 18 (with pgAdmin) and Python 3.11+.
2. **Get the code and the Python packages** (in the VS Code terminal):
   ```bat
   git clone https://github.com/MuhammadOwaisZia/escrow-marketplace.git
   cd escrow-marketplace
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. **Build the database** (creates the `escrow` database, schema, procedures, triggers, ~540k rows, indexes). Put your own postgres password in:
   ```bat
   python scripts\setup_db.py --dsn "postgresql://postgres:YOUR_PASSWORD@localhost:5432/escrow"
   ```
   Prefer pgAdmin? Create a database called `escrow`, then open and run `sql/01_schema.sql` … `05_views_roles.sql` in the Query Tool, run `python data\generate_data.py --dsn …`, and finally run `sql/06_indexes.sql`.
4. **Point the app at the database**: copy `app\.streamlit\secrets.toml.example` to `app\.streamlit\secrets.toml` and put your password in it (this file is git-ignored).
5. **Run the app**:
   ```bat
   cd app
   streamlit run app.py
   ```
   It opens at http://localhost:8501. Use **Signed in as** in the sidebar to switch between the demo users.

On macOS or Linux it is the same, with `source .venv/bin/activate` and forward slashes.

### Demo users

| User | Role | What to show |
|---|---|---|
| Muhammad Owais Zia | Client (Nimbus Labs) | A live contract with milestones in every escrow state, a job with bids waiting, a finished job |
| Syed Munis Ahmed | Client (Indus Retail) | A disputed milestone, an open job |
| Muhammad Darwaish Khan | Freelancer | Work submitted and waiting for approval, earnings |
| Hira Siddiqui | Freelancer | A milestone in dispute, a pending bid |
| Daniyal Shah | Freelancer | Bidding on open jobs |
| Sara Malik | Arbitrator | One fresh dispute to resolve (Hamza and Zoya hold the 3,000 historical ones) |
| Platform Admin | Admin | Audit log, DB Lab |

Any of the 20,000 generated users can be opened with **Sign in as any user ID**.

## How the escrow works

```
pending ──fund──▶ funded ──submit──▶ submitted ──release──▶ released
                    │                    │
                    ├──refund──▶ refunded │
                    └──────dispute───────┴──▶ disputed ──arbitrator──▶ released | refunded
                                  (7 days with no reply: auto-release job ──▶ released)
```

| Procedure | Who | What it does |
|---|---|---|
| `sp_post_job`, `sp_place_bid`, `sp_accept_bid`, `sp_add_milestone` | client / freelancer | Marketplace flow. Accepting a bid locks the job row so two acceptances can't race |
| `sp_fund_milestone` | client | Locks the milestone, then the wallet; debits the wallet, inserts a `deposit`, marks it funded. All or nothing |
| `sp_submit_work` | freelancer | `funded → submitted` |
| `sp_release_milestone` | client | `SELECT … FOR UPDATE` on the milestone; only the first of N concurrent callers succeeds, the rest get *already released* |
| `sp_refund_milestone` | client | Only before work is submitted; after that it has to be a dispute |
| `sp_open_dispute`, `sp_resolve_dispute` | either side / arbitrator | Assigns the least-busy arbitrator; the decision releases or refunds |
| `sp_auto_release_overdue` | scheduled job | Explicit **cursor** with `FOR UPDATE SKIP LOCKED` over overdue submitted milestones |
| `sp_top_up` | anyone | Adds money to a wallet |
| `fn_escrow_integrity()` | check | Returns every milestone where deposits ≠ releases + refunds + held. Should always be empty |

**Safety nets, in layers:** row locks in a fixed order (milestone → wallet, so procedures never deadlock) · `CHECK (wallet_balance >= 0)` · unique indexes "one deposit / release / refund per milestone" · append-only payment and audit tables (UPDATE/DELETE raise an error) · `SECURITY DEFINER` procedures so roles can only move money through the checks.

## Course concepts → where to find them

| Concept (lab) | Where |
|---|---|
| Inheritance, composite types, arrays, ENUMs | `sql/01_schema.sql` (note: PK/UNIQUE/triggers are not inherited, so each child declares its own; a trigger enforces e-mail uniqueness across the hierarchy) |
| B-tree, partial, covering, GIN, trigram and hash indexes; statistics targets | `sql/06_indexes.sql` |
| EXPLAIN ANALYZE, query rewriting | `tests/benchmark_queries.py`, `docs/benchmark_results.md`, DB Lab → Query tuning |
| ACID transactions, row locks (`FOR UPDATE`) | `sql/02_procedures.sql`, `tests/concurrency_release.py` |
| Deadlock detection (40P01) and retry | `tests/deadlock_mvcc.py`, DB Lab → Deadlock |
| MVCC snapshots (`xmin`, REPEATABLE READ) | `tests/deadlock_mvcc.py`, DB Lab → MVCC |
| WAL, checkpoints, crash recovery | `tests/crash_recovery.py` |
| Stored procedures, triggers, cursors | `sql/02_procedures.sql`, `sql/03_triggers.sql`, `sql/04_jobs.sql` |
| Backup and recovery (pg_dump / pg_restore) | `scripts/backup_db.py`, `scripts/restore_db.py`, `tests/backup_restore_demo.py` |
| Views and role-based access | `sql/05_views_roles.sql` (roles `escrow_client`, `escrow_freelancer`, `escrow_arbitrator`, `escrow_admin`) |

Planned extensions from later labs (replication and 2PC, partitioning, backup/restore, MongoDB for chats and evidence) can be added as new numbered files in `sql/` without touching the core.

## Backup and recovery

If tables, rows, procedures or even the whole database get deleted, you can bring everything back from a backup file. Run these from the project folder in the VS Code terminal (PowerShell). They use the password from `app\.streamlit\secrets.toml` and find PostgreSQL in `C:\Program Files\PostgreSQL` by themselves.

**1. Take a backup** (do this after setup and again before every demo):
```powershell
python scripts\backup_db.py
```
This writes `backups\escrow_<date>_<time>.dump` (about 15 MB, compressed). Add `--sql` to also get a readable `.sql` copy you can open in pgAdmin.

**2. Recover after something was deleted:**
```powershell
python scripts\restore_db.py
```
It takes the newest file in `backups\`, asks you to type `yes`, then rebuilds the database from it and prints the row counts and an integrity check. To use a particular file: `python scripts\restore_db.py backups\escrow_initial.dump`. Anything added after the backup was taken is lost, so back up first.

**3. Show it working** (backs up, drops `release_payment`, drops `sp_fund_milestone`, empties `dispute` and `bid`, then recovers and checks that every count matches):
```powershell
python tests\backup_restore_demo.py
```

`backups\escrow_initial.dump` is already in the repo: a full backup of a freshly built database, so you can recover even if you never made one yourself. The scripts find `pg_dump` / `pg_restore` by themselves (PATH, the running server, the Windows registry and PostgreSQL service, common folders, then pgAdmin's own copy). If they still can't, open the Windows **Services** app, double-click **postgresql-x64-18**, copy the folder from *Path to executable*, and run once with `--pg-bin "<that folder>"`; it is remembered after that. pgAdmin can do the same with right-click on the database, then **Backup…** / **Restore…** (format: Custom).

## Switching the theme

The app has two saved looks: `dark` (current) and `light`. Only the colours change; pages, buttons and the database stay the same.

```powershell
python scripts\use_theme.py light    # or: dark
```

Then restart the app. The themes live in `themes\dark` and `themes\light`.

## Running the tests

```bat
set DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/escrow

python tests\concurrency_release.py --workers 50 --rounds 3
python tests\deadlock_mvcc.py
python tests\benchmark_queries.py
```

**Crash recovery** stops the server with `pg_ctl stop -m immediate`, so run it on a separate **practice server** (the proposal uses port 5433), never your main one:

```bat
"C:\Program Files\PostgreSQL\18\bin\initdb.exe" -D C:\pg_practice\data -U postgres -A trust
"C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" start -D C:\pg_practice\data -l C:\pg_practice\server.log -o "-p 5433"
python scripts\setup_db.py --dsn "postgresql://postgres@localhost:5433/escrow" --scale 0.2

python tests\crash_recovery.py --dsn "postgresql://postgres@localhost:5433/escrow" ^
  --pg-ctl "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" ^
  --pgdata C:\pg_practice\data --logfile C:\pg_practice\server.log --pg-options "-p 5433"
```

A sample run is in [docs/crash_recovery_sample.txt](docs/crash_recovery_sample.txt).

## Project layout

```
sql/
  01_schema.sql         types, inheritance hierarchies, tables, constraints
  02_procedures.sql     escrow logic (fund, submit, release, refund, disputes) + integrity check
  03_triggers.sql       audit triggers, append-only ledger, cross-table unique e-mail
  04_jobs.sql           cursor-based auto-release job
  05_views_roles.sql    reporting views, roles and grants, SECURITY DEFINER
  06_indexes.sql        tuning indexes and statistics (run after loading data)
data/generate_data.py   ~540k rows with generate_series + a demo story through the real procedures
scripts/setup_db.py     builds everything in one command
scripts/backup_db.py    pg_dump backup to backups/
scripts/restore_db.py   recovers the database from a backup file
backups/                escrow_initial.dump, a ready-made full backup
tests/                  concurrency, deadlock/MVCC, crash recovery, EXPLAIN ANALYZE benchmark
app/                    Streamlit front end (app.py, views/, ui.py, db.py, escrow_lab.py)
docs/                   benchmark results, demo script, screenshots
```

## Team

| Member | Student ID | Responsibilities |
|---|---|---|
| Muhammad Owais Zia | 68563 | Requirements and schema design, final testing, report, design, demo |
| Syed Munis Ahmed | 68569 | Schema, indexes and query tuning, partitioning, backup, MongoDB |
| Muhammad Darwaish Khan | 69851 | Escrow procedures, Streamlit GUI |

Instructor: Haseeb Mujtaba
