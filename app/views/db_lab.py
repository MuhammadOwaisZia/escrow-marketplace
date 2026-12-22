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
    ui.howto("<b>What it shows:</b> 50 people press “Approve &amp; pay” on the same milestone at the same moment. "
             "The freelancer must be paid exactly once.<br><b>How to use:</b> press <b>Run the test</b>. "
             "A green PASS means 1 payment went through and the other 49 were blocked.")
    n = st.slider("How many people press at once", 2, 100, 50)
    if st.button("Run the test", type="primary"):
        with st.spinner(f"Firing {n} release requests at once ..."):
            r = escrow_lab.run_parallel_release(db.dsn(), n)
        st.session_state.lab_release = r
    r = st.session_state.get("lab_release")
    if not r:
        return
    verdict = (f"✅ PASS: the freelancer was paid once, and {r.blocked} duplicate payments were blocked"
               if r.passed else f"❌ FAIL: {r.succeeded} payments went through")
    st.markdown(f'<div class="{"eh-pass" if r.passed else "eh-fail"}">{verdict}</div>', unsafe_allow_html=True)
    st.write("")
    ui.kpi_row([
        ui.kpi("Payments made", str(r.succeeded), "Must be exactly 1"),
        ui.kpi("Blocked", str(r.blocked), "Refused: already paid"),
        ui.kpi("Freelancer received", ui.money(r.wallet_delta), f"Milestone was {ui.money(r.amount)}"),
    ])
    timeline = sorted(r.timeline)
    fig = go.Figure()
    for outcome, color, name in (("released", "#00b894", "Released"), ("blocked", "#257de0", "Blocked")):
        pts = [t for t in timeline if t[2] == outcome]
        fig.add_trace(go.Bar(x=[p[0] for p in pts], y=[p[1] for p in pts], name=name, marker=dict(color=color, cornerradius=3),
                             hovertemplate="Request %{x}<br>%{y:.1f} ms<extra>" + name + "</extra>"))
    fig.update_layout(title="How long each request took (blocked ones waited for the lock)", height=300,
                      xaxis_title="Request", yaxis_title="ms", bargap=0.25)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    st.caption(f"Milestone #{r.milestone_id} · {r.release_rows} payment row in the database · "
               f"{r.audit_rows} audit log entries for it")


def _deadlock() -> None:
    ui.howto("<b>What it shows:</b> two transactions each lock one wallet and then wait for the other's wallet, so "
             "neither can continue (a deadlock). PostgreSQL notices, cancels one of them, and it retries safely."
             "<br><b>How to use:</b> press <b>Run the deadlock demo</b> and read the log from top to bottom.")
    if st.button("Run the deadlock demo", type="primary"):
        with st.spinner("Two transactions are about to collide ..."):
            st.session_state.lab_deadlock = escrow_lab.run_deadlock_demo(db.dsn())
    log = st.session_state.get("lab_deadlock")
    if log:
        lines = "".join(f'<div class="{"err" if "ERROR" in l else "ok" if "COMMIT" in l else ""}">{ui.esc(l)}</div>' for l in log)
        st.markdown(f'<div class="eh-log">{lines}</div>', unsafe_allow_html=True)


def _mvcc() -> None:
    ui.howto("<b>What it shows:</b> a reader in REPEATABLE READ keeps seeing the old wallet balance even after a "
             "writer adds $100 and commits, because PostgreSQL keeps row versions (MVCC). A new transaction sees the new value."
             "<br><b>How to use:</b> press <b>Run the MVCC demo</b>.")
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
    ui.howto("<b>What it shows:</b> how much faster three key queries got after adding indexes and rewriting one of them, "
             "measured with EXPLAIN ANALYZE.<br><b>How to use:</b> pick a query, then press <b>Run EXPLAIN ANALYZE now</b>.")
    name = st.segmented_control("Query", list(escrow_lab.QUERIES), default="Job search")
    if not name:
        return
    q = escrow_lab.QUERIES[name]
    st.markdown(f"**{q['about']}**  \nWhat we did: {q['fix']}")
    with st.expander("See the SQL"):
        a, b = st.columns(2)
        a.markdown("**Before**")
        a.code(q["before"], language="sql", wrap_lines=True)
        b.markdown("**After**")
        b.code(q["after"], language="sql", wrap_lines=True)
        st.caption("“Before” runs inside a transaction that drops the indexes and is then rolled back "
                   "(DDL is transactional in PostgreSQL), so nothing is changed permanently.")
    if st.button("Run EXPLAIN ANALYZE now", type="primary"):
        with st.spinner("Running each version 3 times ..."):
            st.session_state.lab_tune = (name, escrow_lab.explain_without_indexes(db.dsn(), q["before"], 3),
                                         escrow_lab.explain(db.dsn(), q["after"], 3))
    res = st.session_state.get("lab_tune")
    if res and res[0] == name:
        _, (tb, pb), (ta, pa) = res
        c1, c2 = st.columns(2)
        ui.kpi_row([ui.kpi("Before", f"{tb:.2f} ms", "Without the indexes"),
                    ui.kpi("After", f"{ta:.2f} ms", "With indexes and rewrite"),
                    ui.kpi("Faster by", f"{tb / ta:.1f}×" if ta else "–", "Median of 3 runs")])
        p1, p2 = st.columns(2)
        with p1.expander("Before plan"):
            st.code(pb)
        with p2.expander("After plan"):
            st.code(pa)
    bench = ROOT / "docs" / "benchmark_results.md"
    if bench.exists():
        with st.expander("Saved results from tests/benchmark_queries.py"):
            text = bench.read_text(encoding="utf-8")
            st.markdown(text.split("\n## ")[0])


def _jobs_integrity() -> None:
    c1, c2 = st.columns(2)
    with c1, st.container(border=True):
        st.markdown("#### Auto-release job")
        st.caption("Pays the freelancer when a client hasn't answered for N days after delivery. "
                   "Written with a cursor in PL/pgSQL.")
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
        st.markdown("#### Money check")
        st.caption("Checks every milestone: money in = money paid out + refunded + still held. "
                   "0 problems means no money was created or lost.")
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
    ui.header("DB Lab", "The database experiments from the course. Pick a tab and press its button.")
    tabs = st.tabs(["Double payment", "Deadlock", "MVCC", "Query speed", "Auto-release & money check"])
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
