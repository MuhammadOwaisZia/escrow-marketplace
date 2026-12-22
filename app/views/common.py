"""Pieces shared by the client and freelancer pages."""
from __future__ import annotations

import streamlit as st

import db
import ui


def milestones_for(job_ids: list[int]):
    if not job_ids:
        return None
    return db.df("""SELECT milestone_id, job_id, title, amount, due_date, status::text AS status, work_note,
                           funded_at, submitted_at, closed_at
                    FROM milestone WHERE job_id = ANY(%s) ORDER BY job_id, milestone_id""", (job_ids,))


def _act(sql: str, params, ok_msg: str) -> None:
    ok, res = db.call(sql, params)
    if ok:
        ui.flash(ok_msg)
        st.rerun()
    else:
        st.error(res)


def _dispute_form(user: dict, m) -> None:
    with st.form(f"disp_{m.milestone_id}", border=False):
        st.markdown("**Open a dispute**")
        st.caption("The money stays locked in escrow until an arbitrator decides.")
        reason = st.text_area("What went wrong?", height=90)
        ev = st.text_input("Evidence (file names or links, comma separated)", placeholder="screenshot.png, brief.pdf")
        if st.form_submit_button("Open dispute", type="primary", width="stretch"):
            if not reason.strip():
                st.error("Please describe the problem")
            else:
                evidence = [e.strip() for e in ev.split(",") if e.strip()]
                _act("CALL sp_open_dispute(%s,%s,%s,%s,NULL)", (user["user_id"], int(m.milestone_id), reason, evidence),
                     "Dispute opened. An arbitrator has been assigned.")


def milestone_row(m, user: dict, side: str) -> None:
    """One milestone with its escrow stepper and the actions this side may take."""
    with st.container(border=True):
        a, b, c = st.columns([2, 3, 1.3], vertical_alignment="center")
        due = f"due {m.due_date:%d %b}" if m.due_date is not None else ""
        a.markdown(f'<div style="font-weight:700;color:#0F172A">{ui.esc(m.title)}</div>'
                   f'<div class="eh-meta">{ui.money(m.amount)} · {due} · #{m.milestone_id}</div>',
                   unsafe_allow_html=True)
        b.markdown(ui.stepper(m.status), unsafe_allow_html=True)
        uid, mid = user["user_id"], int(m.milestone_id)

        with c:
            if side == "client":
                if m.status == "pending":
                    if st.button(f"Fund {ui.money(m.amount, 0)}", key=f"fund{mid}", type="primary", width="stretch"):
                        _act("CALL sp_fund_milestone(%s,%s)", (uid, mid), f"{ui.money(m.amount)} moved into escrow")
                elif m.status == "submitted":
                    if st.button("Approve & pay", key=f"rel{mid}", type="primary", width="stretch"):
                        _act("CALL sp_release_milestone(%s,%s)", (uid, mid), f"{ui.money(m.amount)} released to the freelancer")
                elif m.status == "funded":
                    if st.button("Pay now", key=f"rel{mid}", width="stretch"):
                        _act("CALL sp_release_milestone(%s,%s)", (uid, mid), f"{ui.money(m.amount)} released to the freelancer")
            else:
                if m.status == "funded":
                    with st.popover("Submit work", width="stretch"):
                        with st.form(f"sub{mid}", border=False):
                            note = st.text_area("Delivery note", placeholder="Link to the files, what was done ...")
                            if st.form_submit_button("Submit for approval", type="primary", width="stretch"):
                                _act("CALL sp_submit_work(%s,%s,%s)", (uid, mid, note), "Work submitted. The client has been notified.")
                elif m.status == "pending":
                    st.caption("Waiting for the client to fund")
                elif m.status == "submitted":
                    st.caption("Waiting for approval")

            if m.status in ("funded", "submitted"):
                with st.popover("Other actions", width="stretch"):
                    if side == "client" and m.status == "funded":
                        with st.form(f"ref{mid}", border=False):
                            st.markdown("**Cancel and refund**")
                            reason = st.text_input("Reason", "No longer needed")
                            if st.form_submit_button("Refund to my wallet", width="stretch"):
                                _act("CALL sp_refund_milestone(%s,%s,%s)", (uid, mid, reason), f"{ui.money(m.amount)} refunded to your wallet")
                        st.divider()
                    _dispute_form(user, m)
            if m.status == "disputed":
                st.caption("An arbitrator is reviewing this")
            if m.status in ("released", "refunded"):
                when = f"{m.closed_at:%d %b %Y}" if m.closed_at is not None else ""
                st.markdown(ui.badge(m.status) + f'<div class="eh-meta">{when}</div>', unsafe_allow_html=True)

        if m.work_note and m.status in ("submitted", "disputed", "released"):
            st.markdown(f'<div class="eh-quote">📦 {ui.esc(m.work_note)}</div>', unsafe_allow_html=True)
