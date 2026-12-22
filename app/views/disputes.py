"""Arbitrator queue: review disputes and decide release or refund."""
from __future__ import annotations

import streamlit as st

import db
import ui


def render() -> None:
    user = st.session_state.user
    if user["role"] not in ("arbitrator", "admin"):
        ui.header("Disputes", "Only arbitrators can see this page.", "Arbitration")
        return
    uid = user["user_id"]
    ui.header("Disputes", "Review the evidence and decide where the escrowed money goes. Your decision is final.",
              "Arbitration")

    stats = db.one("""SELECT count(*) FILTER (WHERE d.status = 'open') AS open_all,
                             count(*) FILTER (WHERE d.status = 'open' AND d.arbitrator_id = %(u)s) AS open_mine,
                             count(*) FILTER (WHERE d.status = 'resolved' AND d.arbitrator_id = %(u)s) AS done_mine,
                             coalesce(sum(m.amount) FILTER (WHERE d.status = 'open'), 0) AS at_stake
                      FROM dispute d JOIN milestone m USING (milestone_id)""", {"u": uid})
    ui.kpi_row([
        ui.kpi("Assigned to you", f"{stats['open_mine']:,}", "Open disputes", "⚖️", "#FEF3C7"),
        ui.kpi("Open on platform", f"{stats['open_all']:,}", "Across all arbitrators", "📂", "#E0F2FE"),
        ui.kpi("Money at stake", ui.short_money(stats["at_stake"]), "Locked in disputed milestones", "🔒", "#FEE2E2"),
        ui.kpi("You resolved", f"{stats['done_mine']:,}", "All time", "✅", "#DCFCE7"),
    ])
    st.write("")

    c1, c2 = st.columns([2, 2], vertical_alignment="bottom")
    scope = c1.segmented_control("Show", ["Assigned to me", "All open", "Resolved"], default="Assigned to me")
    cond = {"Assigned to me": "status = 'open' AND arbitrator_id = %(u)s",
            "All open": "status = 'open'",
            "Resolved": "status = 'resolved'"}[scope or "Assigned to me"]
    order = "resolved_at DESC" if scope == "Resolved" else "(raised_by IN (SELECT user_id FROM client WHERE email LIKE '%%@escrow.demo')) DESC, opened_at DESC"
    rows = db.df(f"SELECT * FROM v_dispute_queue WHERE {cond} ORDER BY {order} LIMIT 10", {"u": uid})
    c2.caption("Showing up to 10 · newest first")

    if rows.empty:
        ui.empty("Nothing to review. Nice.", "🎉")
        return

    for d in rows.itertuples():
        with st.container(border=True):
            l, r = st.columns([3, 1])
            l.markdown(f'<div class="eh-item-title">{ui.esc(d.job_title)}</div>'
                       f'<div class="eh-meta">Dispute #{d.dispute_id} · milestone “{ui.esc(d.milestone_title)}” · '
                       f'opened {ui.ago(d.opened_at)}</div>', unsafe_allow_html=True)
            r.markdown(f'<div style="text-align:right">{ui.badge(d.status)}<div class="eh-money" style="margin-top:6px">'
                       f'{ui.money(d.amount)}</div><div class="eh-meta">in escrow</div></div>', unsafe_allow_html=True)

            p1, p2 = st.columns(2)
            raised_by_client = d.raised_by == d.client_id
            p1.markdown(ui.person(d.client_name, "Client" + (" · raised the dispute" if raised_by_client else ""), 34),
                        unsafe_allow_html=True)
            p2.markdown(ui.person(d.freelancer_name or "—", "Freelancer" + ("" if raised_by_client else " · raised the dispute"), 34),
                        unsafe_allow_html=True)

            st.markdown(f'<div class="eh-quote"><b>Complaint:</b> {ui.esc(d.reason)}</div>', unsafe_allow_html=True)
            if d.work_note:
                st.markdown(f'<div class="eh-quote"><b>Delivery note:</b> {ui.esc(d.work_note)}</div>', unsafe_allow_html=True)
            if len(d.evidence):
                st.markdown("Evidence: " + ui.chips(d.evidence), unsafe_allow_html=True)

            if d.status == "open":
                with st.form(f"res{d.dispute_id}", border=False):
                    dec = st.radio("Decision", ["release", "refund"], horizontal=True,
                                   format_func=lambda x: {"release": f"Pay the freelancer ({ui.money(d.amount)})",
                                                          "refund": f"Refund the client ({ui.money(d.amount)})"}[x])
                    note = st.text_input("Reason for the decision", placeholder="Shown to both sides")
                    if st.form_submit_button("Resolve dispute", type="primary"):
                        ok, res = db.call("CALL sp_resolve_dispute(%s,%s,%s,%s)", (uid, int(d.dispute_id), dec, note))
                        if ok:
                            ui.flash(f"Dispute #{d.dispute_id} resolved: {'paid to freelancer' if dec == 'release' else 'refunded to client'}")
                            st.rerun()
                        else:
                            st.error(res)
            else:
                st.markdown(f"**Decision:** {'Released to freelancer' if d.decision == 'release' else 'Refunded to client'}"
                            + (f" · {ui.esc(d.decision_note)}" if d.decision_note else ""), unsafe_allow_html=True)
