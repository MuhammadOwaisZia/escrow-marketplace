"""Client workspace: post jobs, hire, fund and release milestones."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

import db
import ui
from views.common import milestone_row, milestones_for
from views.job_board import CATEGORIES, SKILLS


@st.dialog("Post a new job", width="large")
def post_job_dialog(user: dict) -> None:
    with st.form("post_job", border=False):
        title = st.text_input("Job title", placeholder="e.g. Build a booking system in Django")
        desc = st.text_area("Description", placeholder="What needs to be done, what does good look like?", height=120)
        c1, c2 = st.columns(2)
        cat = c1.selectbox("Category", CATEGORIES)
        budget = c2.number_input("Budget (USD)", min_value=10.0, value=1000.0, step=50.0)
        skills = st.multiselect("Required skills", SKILLS, max_selections=6)
        if st.form_submit_button("Publish job", type="primary", width="stretch"):
            ok, res = db.call("CALL sp_post_job(%s,%s,%s,%s,%s,%s,NULL)",
                              (user["user_id"], title, desc, skills, budget, cat))
            if ok:
                ui.flash(f"Job #{res} is live on the job board")
                st.rerun()
            else:
                st.error(res)


def _bids(job_id: int):
    return db.df("""SELECT b.bid_id, b.amount, b.proposal, b.status::text AS status, b.created_at,
                           f.user_id, f.full_name, f.rating, f.hourly_rate, f.headline, f.skills,
                           (SELECT count(*) FROM release_payment r WHERE r.freelancer_id = f.user_id) AS jobs_paid
                    FROM bid b JOIN freelancer f ON f.user_id = b.freelancer_id
                    WHERE b.job_id = %s ORDER BY (b.status = 'pending') DESC, f.rating DESC, b.amount""", (job_id,))


def _job_header(job) -> None:
    l, r = st.columns([3, 1])
    l.markdown(f'<div class="eh-item-title">{ui.esc(job.title)}</div>'
               f'<div class="eh-meta">Job #{job.job_id} · {ui.esc(job.category)} · posted {ui.ago(job.posted_at)}</div>'
               f'<div style="margin-top:6px">{ui.chips(job.required_skills)}</div>', unsafe_allow_html=True)
    r.markdown(f'<div style="text-align:right">{ui.badge(job.status)}<div class="eh-money" style="margin-top:6px">'
               f'{ui.money(job.budget, 0)}</div></div>', unsafe_allow_html=True)


def _hiring(user: dict, job) -> None:
    bids = _bids(int(job.job_id))
    pending = bids[bids.status == "pending"]
    st.markdown(f"**{len(pending)} proposal{'s' if len(pending) != 1 else ''}**")
    if pending.empty:
        st.caption("No proposals yet. Freelancers see this job on the job board.")
    for b in pending.head(6).itertuples():
        with st.container(border=True):
            c1, c2, c3 = st.columns([2.4, 1, 1], vertical_alignment="center")
            c1.markdown(ui.person(b.full_name, f"⭐ {b.rating} · {ui.esc(b.headline)} · {b.jobs_paid} jobs paid"),
                        unsafe_allow_html=True)
            c2.markdown(f'<div class="eh-money">{ui.money(b.amount, 0)}</div>', unsafe_allow_html=True)
            if c3.button("Hire", key=f"hire{b.bid_id}", type="primary", width="stretch"):
                ok, res = db.call("CALL sp_accept_bid(%s,%s)", (user["user_id"], int(b.bid_id)))
                if ok:
                    ui.flash(f"You hired {b.full_name}. Add a milestone and fund it to get started.")
                    st.rerun()
                else:
                    st.error(res)
            if b.proposal:
                st.markdown(f'<div class="eh-quote">{ui.esc(b.proposal)}</div>', unsafe_allow_html=True)
    if len(pending) > 6:
        st.caption(f"+ {len(pending) - 6} more proposals")


def _contract(user: dict, job, ms) -> None:
    fl = db.one("SELECT full_name, rating, headline FROM freelancer WHERE user_id = %s", (int(job.freelancer_id),))
    mine = ms[ms.job_id == job.job_id] if ms is not None else None
    paid = mine[mine.status == "released"].amount.sum() if mine is not None else 0
    held = mine[mine.status.isin(["funded", "submitted", "disputed"])].amount.sum() if mine is not None else 0

    c1, c2, c3 = st.columns([2, 1, 1])
    c1.markdown(ui.person(fl["full_name"], f"⭐ {fl['rating']} · {ui.esc(fl['headline'])}", 36), unsafe_allow_html=True)
    c2.markdown(ui.stat("In escrow", ui.money(held)), unsafe_allow_html=True)
    c3.markdown(ui.stat("Paid", ui.money(paid)), unsafe_allow_html=True)

    if mine is None or mine.empty:
        st.info("Add the first milestone, then fund it so the freelancer can start.")
    else:
        for m in mine.itertuples():
            milestone_row(m, user, "client")

    if job.status in ("in_progress", "completed"):
        with st.popover("＋ Add milestone"):
            with st.form(f"addms{job.job_id}", border=False):
                t = st.text_input("Milestone", placeholder="e.g. First draft")
                a = st.number_input("Amount (USD)", min_value=1.0, value=max(1.0, float(job.budget) / 2), step=10.0)
                d = st.date_input("Due date", value=date.today() + timedelta(days=14))
                fund = st.checkbox("Fund it now", value=True)
                if st.form_submit_button("Add milestone", type="primary", width="stretch"):
                    ok, mid = db.call("CALL sp_add_milestone(%s,%s,%s,%s,%s,NULL)",
                                      (user["user_id"], int(job.job_id), t or "Milestone", a, d))
                    if ok and fund:
                        ok, mid = db.call("CALL sp_fund_milestone(%s,%s)", (user["user_id"], mid))
                    if ok:
                        ui.flash("Milestone added" + (" and funded" if fund else ""))
                        st.rerun()
                    else:
                        st.error(mid)


def render() -> None:
    user = st.session_state.user
    if user["role"] != "client":
        ui.header("My jobs", "This page is for clients.", "Client")
        return
    h, b = st.columns([4, 1], vertical_alignment="bottom")
    with h:
        ui.header("My jobs", "Hire freelancers, fund milestones into escrow and pay when the work is approved.", "Client")
    if b.button("＋ Post a job", type="primary", width="stretch"):
        post_job_dialog(user)

    jobs = db.df("""SELECT job_id, title, category, required_skills, budget, status::text AS status, posted_at, freelancer_id
                    FROM job WHERE client_id = %s ORDER BY posted_at DESC LIMIT 200""", (user["user_id"],))
    if jobs.empty:
        ui.empty("You haven't posted a job yet. Post one and freelancers can start sending proposals.", "📝")
        return

    ms = milestones_for([int(x) for x in jobs.job_id])
    groups = {"In progress": jobs[jobs.status == "in_progress"],
              "Hiring": jobs[jobs.status == "open"],
              "Completed": jobs[jobs.status.isin(["completed", "cancelled"])]}
    tabs = st.tabs([f"{k}  ({len(v)})" for k, v in groups.items()])
    for tab, (name, group) in zip(tabs, groups.items()):
        with tab:
            if group.empty:
                ui.empty("No jobs here yet.", "📭")
            for job in group.itertuples():
                with st.container(border=True):
                    _job_header(job)
                    st.divider()
                    if job.status == "open":
                        _hiring(user, job)
                    elif pd.isna(job.freelancer_id):
                        st.caption("This job was closed without hiring anyone.")
                    else:
                        _contract(user, job, ms)
