"""DB Lab: run the course experiments live from the GUI."""
from __future__ import annotations

from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

import db
import escrow_lab
import ui

ROOT = Path(__file__).resolve().parents[2]


def _concurrency() -> None:
    st.markdown("##### 50 parallel releases on one milestone")
    st.caption("Creates a fresh funded and delivered milestone, opens N connections, lines them up on a barrier and "
               "fires `CALL sp_release_milestone(...)` from all of them at the same instant.")
    n = st.slider("Parallel requests", 2, 100, 50)
    if st.button("Run the double-release test", type="primary"):
        with st.spinner(f"Firing {n} release requests at once ..."):
            r = escrow_lab.run_parallel_release(db.dsn(), n)
        st.session_state.lab_release = r
    r = st.session_state.get("lab_release")
    if not r:
        return
    st.markdown(f'<div class="{"eh-pass" if r.passed else "eh-fail"}">'
                f'{"✅ PASS" if r.passed else "❌ FAIL"} · {r.attempts} requests → {r.succeeded} release, '
                f'{r.blocked} blocked · milestone #{r.milestone_id}</div>', unsafe_allow_html=True)
    st.write("")
    ui.kpi_row([
        ui.kpi("Successful releases", str(r.succeeded), "Must be exactly 1", "💸", "#DCFCE7"),
        ui.kpi("Blocked double releases", str(r.blocked), "Refused after waiting for the lock", "🛑", "#FEE2E2"),
        ui.kpi("release_payment rows", str(r.release_rows), "Unique index backs this up", "🧾", "#EEF2FF"),
        ui.kpi("Wallet change", ui.money(r.wallet_delta), f"Milestone was {ui.money(r.amount)}", "👛", "#E0F2FE"),
    ])
    timeline = sorted(r.timeline)
    fig = go.Figure()
    for outcome, color, name in (("released", "#00b894", "Released"), ("blocked", "#257de0", "Blocked")):
        pts = [t for t in timeline if t[2] == outcome]
        fig.add_trace(go.Bar(x=[p[0] for p in pts], y=[p[1] for p in pts], name=name, marker=dict(color=color, cornerradius=3),
                             hovertemplate="Request %{x}<br>%{y:.1f} ms<extra>" + name + "</extra>"))
    fig.update_layout(title="Time each request took (blocked ones waited for the row lock)", height=300,
                      xaxis_title="Request", yaxis_title="ms", bargap=0.25)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    st.caption(f"Audit log entries for this release: {r.audit_rows} (the release row and the milestone status change).")


def _deadlock() -> None:
    st.markdown("##### Deadlock detection and retry")
    st.caption("T1 locks wallet A then B, T2 locks B then A. PostgreSQL detects the cycle (error 40P01), rolls one "
               "back, and it retries in a fixed order. The real procedures always lock in a fixed order, so they never hit this.")
    if st.button("Run the deadlock demo", type="primary"):
        with st.spinner("Two transactions are about to collide ..."):
            st.session_state.lab_deadlock = escrow_lab.run_deadlock_demo(db.dsn())
    log = st.session_state.get("lab_deadlock")
    if log:
        lines = "".join(f'<div class="{"err" if "ERROR" in l else "ok" if "COMMIT" in l else ""}">{ui.esc(l)}</div>' for l in log)
        st.markdown(f'<div class="eh-log">{lines}</div>', unsafe_allow_html=True)


def _mvcc() -> None:
    st.markdown("##### MVCC snapshot isolation")
    st.caption("A REPEATABLE READ transaction keeps reading the row version (xmin) it first saw, even after another "
               "session commits a change.")
    if st.button("Run the MVCC demo", type="primary"):
        st.session_state.lab_mvcc = escrow_lab.run_mvcc_demo(db.dsn())
    rows = st.session_state.get("lab_mvcc")
    if rows:
        for who, step, seen in rows:
            with st.container(border=True):
                a, b, c = st.columns([0.8, 2, 2])
                a.markdown(ui.badge("funded" if who == "Reader" else "submitted").replace("Funded", "Reader").replace("Submitted", "Writer"),
                           unsafe_allow_html=True)
                b.markdown(step)
                c.markdown(f"**{seen}**")


def _tuning() -> None:
    st.markdown("##### Query tuning with EXPLAIN ANALYZE")
    name = st.segmented_control("Query", list(escrow_lab.QUERIES), default="Job search")
    if not name:
        return
    q = escrow_lab.QUERIES[name]
    st.caption(q["about"] + " **What was done:** " + q["fix"])
    a, b = st.columns(2)
    a.markdown("**Before**")
    a.code(q["before"], language="sql", wrap_lines=True)
    b.markdown("**After**")
    b.code(q["after"], language="sql", wrap_lines=True)
    st.caption("“Before” runs inside a transaction that drops the tuning indexes and is then rolled back "
               "(DDL is transactional in PostgreSQL), so nothing is changed permanently.")
    if st.button("Run EXPLAIN ANALYZE now", type="primary"):
        with st.spinner("Running each version 3 times ..."):
            st.session_state.lab_tune = (name, escrow_lab.explain_without_indexes(db.dsn(), q["before"], 3),
                                         escrow_lab.explain(db.dsn(), q["after"], 3))
    res = st.session_state.get("lab_tune")
    if res and res[0] == name:
        _, (tb, pb), (ta, pa) = res
        c1, c2 = st.columns(2)
        ui.kpi_row([ui.kpi("Before", f"{tb:.2f} ms", "No tuning indexes", "🐢", "#FFEDD5"),
                    ui.kpi("After", f"{ta:.2f} ms", "Indexes + rewrite", "⚡", "#DCFCE7"),
                    ui.kpi("Speed-up", f"{tb / ta:.1f}×" if ta else "–", "Median of 3 runs", "🚀", "#EEF2FF")])
        p1, p2 = st.columns(2)
        with p1.expander("Before plan"):
            st.code(pb)
        with p2.expander("After plan"):
            st.code(pa)
    bench = ROOT / "docs" / "benchmark_results.md"
    if bench.exists():
        with st.expander("Saved results from tests/benchmark_queries.py", expanded=True):
            text = bench.read_text(encoding="utf-8")
            st.markdown(text.split("\n## ")[0])


def _jobs_integrity() -> None:
    c1, c2 = st.columns(2)
    with c1, st.container(border=True):
        st.markdown("##### Auto-release job (cursor)")
        st.caption("Pays every milestone the client has left unanswered for N days after delivery. "
                   "Uses an explicit cursor with FOR UPDATE SKIP LOCKED.")
        waiting = db.df("""SELECT count(*) AS n, coalesce(sum(amount),0) AS total FROM milestone
                           WHERE status = 'submitted' AND submitted_at < now() - make_interval(days => 7)""").iloc[0]
        st.markdown(f"**{int(waiting.n):,}** milestones ({ui.short_money(waiting.total)}) are overdue by more than 7 days.")
        days = st.number_input("Days without response", 1, 60, 7)
        if st.button("Run auto-release now", type="primary"):
            ok, n = db.call("CALL sp_auto_release_overdue(%s, NULL)", (int(days),))
            st.success(f"Released {n:,} milestone(s)") if ok else st.error(n)
        runs = db.df("SELECT run_id, started_at, finished_at, processed FROM job_run ORDER BY run_id DESC LIMIT 5")
        if not runs.empty:
            st.dataframe(runs, hide_index=True, width="stretch")
    with c2, st.container(border=True):
        st.markdown("##### Escrow integrity check")
        st.caption("For every milestone: deposits = releases + refunds + money still held. Zero rows means no money "
                   "was created or lost.")
        if st.button("Check all milestones", type="primary"):
            bad = db.df("SELECT * FROM fn_escrow_integrity()")
            n = db.scalar("SELECT count(*) FROM milestone")
            if bad.empty:
                st.markdown(f'<div class="eh-pass">✅ {n:,} milestones checked · 0 problems</div>', unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="eh-fail">❌ {len(bad)} problems</div>', unsafe_allow_html=True)
                st.dataframe(bad, hide_index=True)
        counts = db.df("""SELECT 'users' t, (SELECT count(*) FROM users) n UNION ALL SELECT 'jobs', count(*) FROM job
                          UNION ALL SELECT 'bids', count(*) FROM bid UNION ALL SELECT 'milestones', count(*) FROM milestone
                          UNION ALL SELECT 'payments', count(*) FROM payment UNION ALL SELECT 'audit log', count(*) FROM audit_log""")
        st.markdown(" · ".join(f"**{int(r.n):,}** {r.t}" for r in counts.itertuples()) +
                    f"  \nTotal **{int(counts.n.sum()):,}** rows")


def render() -> None:
    ui.header("DB Lab", "Run the course experiments against the live database: locking, deadlocks, MVCC, "
              "query tuning, the cursor job and an integrity check.", "Advanced Databases")
    tabs = st.tabs(["🔒 Double release", "💥 Deadlock", "🕰️ MVCC", "⚡ Query tuning", "🤖 Jobs & integrity"])
    with tabs[0]:
        _concurrency()
    with tabs[1]:
        _deadlock()
    with tabs[2]:
        _mvcc()
    with tabs[3]:
        _tuning()
    with tabs[4]:
        _jobs_integrity()
