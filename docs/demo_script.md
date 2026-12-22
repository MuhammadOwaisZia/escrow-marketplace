# Live demo script (about 10 minutes)

Before the presentation: run `python scripts/setup_db.py …` so the data is fresh, start the app, and start the practice server on port 5433 for the crash demo.

## 1. The marketplace (2 min)
1. Signed in as **Muhammad Owais Zia** → **Overview**: money held in escrow, paid out, refunded; charts come straight from the `payment` inheritance parent (`tableoid::regclass` tells deposit / release / refund apart).
2. **My jobs → Hiring**: "Design a brand identity" has proposals. Click **Hire** on Hira. (`sp_accept_bid` locks the job row; the other bids become rejected.)

## 2. Client funds escrow, freelancer delivers, safe release (3 min)
1. On the hired job click **＋ Add milestone**, keep **Fund it now** ticked. Wallet in the sidebar drops, "held in escrow" rises.
2. Switch to **Hira Siddiqui** → **My contracts** → **Submit work** with a short note.
3. Switch back to **Owais** → **Approve & pay**. The stepper turns to *Paid*.
4. Switch to **Platform Admin** → **Audit log**: the wallet change, the `release_payment` row and the milestone status change, all with the same transaction id. Click a row to see before/after JSON.

## 3. Blocked double release (2 min)
1. **DB Lab → Double release**, 50 requests, **Run**. Result: 1 release, 49 blocked, wallet changed once.
2. Explain: the first call takes `SELECT … FOR UPDATE` on the milestone, the other 49 wait, then see `released` and raise an error. The unique index `release_one_per_milestone` would stop it even if the code were wrong.
3. Optional: **Deadlock** and **MVCC** tabs.

## 4. Disputes (1 min)
1. **Sara Malik** → **Disputes**: Omar's complaint about Hira's Shopify theme, with evidence. Choose **Refund the client**, **Resolve**.

## 5. Query tuning (1 min)
1. **DB Lab → Query tuning**: run each query. "Before" drops the indexes inside a transaction that is rolled back, so it is safe to run live.

## 6. Crash recovery (1–2 min, terminal)
```bat
python tests\crash_recovery.py --dsn "postgresql://postgres@localhost:5433/escrow" --pg-ctl "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" --pgdata C:\pg_practice\data --logfile C:\pg_practice\server.log --pg-options "-p 5433"
```
Point at: 5/5 committed payments survive, the uncommitted 999,999 top-up is gone, and the log lines *"database system was not properly shut down; automatic recovery in progress"* and *"redo starts at …"*.

## 7. Backup and recovery (1 min, terminal)
Before the presentation run `python scripts\backup_db.py`. If anything gets deleted, or to show it on purpose:
```powershell
python tests\backup_restore_demo.py
```
It drops a payment table and a procedure, empties the disputes and bids, then restores the backup and shows every row count matching again.
