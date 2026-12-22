"""Freelancer workspace: active contracts, submitting work, proposals."""
from __future__ import annotations

import streamlit as st

import db
import ui
from views.common import milestone_row, milestones_for


def render() -> None:
    user = st.session_state.user
    if user["role"] != "freelancer":
        ui.header("My contracts", "This page is for freelancers.", "Freelancer")
        return
    uid = user["user_id"]
    ui.header("My contracts", "Deliver your milestones and get paid from escrow the moment the client approves.", "Freelancer")

    stats = db.one("""
        SELECT (SELECT coalesce(sum(amount),0) FROM release_payment WHERE freelancer_id = %(u)s) AS earned,
               (SELECT coalesce(sum(m.amount),0) FROM milestone m JOIN job j USING (job_id)
                 WHERE j.freelancer_id = %(u)s AND m.status IN ('funded','submitted','disputed')) AS held,
               (SELECT count(*) FROM job WHERE freelancer_id = %(u)s AND status = 'in_progress') AS active,
               (SELECT count(*) FROM bid WHERE freelancer_id = %(u)s AND status = 'pending') AS pending_bids,
               (SELECT rating FROM freelancer WHERE user_id = %(u)s) AS rating""", {"u": uid})
    ui.kpi_row([
        ui.kpi("Earned", ui.money(stats["earned"], 0), "Released to your wallet", "💸", "#DCFCE7"),
        ui.kpi("Secured in escrow", ui.money(stats["held"], 0), "Funded by clients, waiting on you", "🔒", "#EEF2FF"),
        ui.kpi("Active contracts", str(stats["active"]), f"{stats['pending_bids']} proposals waiting", "🤝", "#E0F2FE"),
        ui.kpi("Rating", f"{stats['rating']:.2f}", "Out of 5", "⭐", "#FEF3C7"),
    ])
    st.write("")

    t1, t2, t3 = st.tabs(["Active contracts", "Proposals", "Finished"])
    jobs = db.df("""SELECT j.job_id, j.title, j.budget, j.status::text AS status, j.posted_at, j.category,
                           c.full_name AS client_name, c.company_name
                    FROM job j JOIN client c ON c.user_id = j.client_id
                    WHERE j.freelancer_id = %s ORDER BY j.posted_at DESC LIMIT 100""", (uid,))
    ms = milestones_for([int(x) for x in jobs.job_id]) if not jobs.empty else None

    def contracts(rows, show_actions: bool):
        if rows.empty:
            ui.empty("Nothing here yet. Send proposals from the job board.", "🧭")
        for job in rows.itertuples():
            with st.container(border=True):
                l, r = st.columns([3, 1])
                l.markdown(f'<div class="eh-item-title">{ui.esc(job.title)}</div>'
                           f'<div class="eh-meta">for {ui.esc(job.company_name or job.client_name)} · Job #{job.job_id}</div>',
                           unsafe_allow_html=True)
                r.markdown(f'<div style="text-align:right">{ui.badge(job.status)}'
                           f'<div class="eh-money" style="margin-top:6px">{ui.money(job.budget, 0)}</div></div>',
                           unsafe_allow_html=True)
                mine = ms[ms.job_id == job.job_id] if ms is not None else None
                if mine is None or mine.empty:
                    st.caption("The client hasn't added a milestone yet.")
                else:
                    for m in mine.itertuples():
                        milestone_row(m, user, "freelancer")

    with t1:
        contracts(jobs[jobs.status == "in_progress"], True)
    with t3:
        contracts(jobs[jobs.status == "completed"].head(15), False)
    with t2:
        bids = db.df("""SELECT b.bid_id, j.job_id, j.title, b.amount, b.status::text AS status, b.created_at, j.budget
                        FROM bid b JOIN job j USING (job_id)
                        WHERE b.freelancer_id = %s ORDER BY b.created_at DESC LIMIT 100""", (uid,))
        if bids.empty:
            ui.empty("No proposals yet.", "✉️")
        else:
            bids["status"] = bids.status.str.replace("_", " ").str.title()
            st.dataframe(bids[["job_id", "title", "amount", "budget", "status", "created_at"]], hide_index=True,
                         width="stretch",
                         column_config={"job_id": st.column_config.NumberColumn("Job", format="#%d"),
                                        "title": "Job title",
                                        "amount": st.column_config.NumberColumn("Your price", format="$%.2f"),
                                        "budget": st.column_config.NumberColumn("Budget", format="$%.2f"),
                                        "status": "Status",
                                        "created_at": st.column_config.DatetimeColumn("Sent", format="D MMM YYYY")})
