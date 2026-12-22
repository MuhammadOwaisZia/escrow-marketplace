"""Wallet: balance, top-up and the user's payment history."""
from __future__ import annotations

import streamlit as st

import db
import ui

KIND = {"deposit": "Funded escrow", "release": "Payment received", "refund": "Refund"}


def render() -> None:
    user = st.session_state.user
    uid = user["user_id"]
    ui.header("Wallet", "Your balance and every payment that touched it.", "Money")

    l, r = st.columns([1.2, 1])
    with l:
        st.markdown(f'<div class="eh-wallet" style="padding:22px 24px"><div class="t">Available balance</div>'
                    f'<div class="v" style="font-size:38px">{ui.money(user["wallet_balance"])}</div>'
                    f'<div class="t" style="text-transform:none;letter-spacing:0;font-weight:500;margin-top:6px">'
                    f'{ui.esc(user["full_name"])} · user #{uid}</div></div>', unsafe_allow_html=True)
    with r, st.container(border=True):
        st.markdown("**Add funds**")
        st.caption("Simulates a card or bank top-up.")
        amt = st.segmented_control("Amount", [100, 500, 1000, 5000], default=500, format_func=lambda v: f"${v:,}",
                                   label_visibility="collapsed")
        if st.button("Top up", type="primary", width="stretch", disabled=not amt):
            ok, res = db.call("CALL sp_top_up(%s,%s)", (uid, amt))
            if ok:
                ui.flash(f"{ui.money(amt)} added to your wallet")
                st.rerun()
            else:
                st.error(res)

    hist = db.df("""SELECT h.created_at, h.kind, h.direction, h.amount, h.milestone_id, m.title AS milestone,
                           j.title AS job, h.note
                    FROM v_payment_history h
                    JOIN milestone m ON m.milestone_id = h.milestone_id
                    JOIN job j ON j.job_id = m.job_id
                    WHERE h.party_id = %s ORDER BY h.created_at DESC LIMIT 200""", (uid,))
    st.write("")
    st.markdown("#### Payment history")
    if hist.empty:
        ui.empty("No payments yet.", "🧾")
        return
    hist["type"] = hist.kind.map(KIND)
    hist["signed"] = [("+" if d == "in" else "−") + ui.money(a) for d, a in zip(hist.direction, hist.amount)]
    hist["note"] = hist.note.fillna("")
    st.dataframe(hist[["created_at", "type", "job", "milestone", "signed", "note"]], hide_index=True, width="stretch",
                 column_config={"created_at": st.column_config.DatetimeColumn("Date", format="D MMM YYYY, HH:mm"),
                                "type": "Type", "job": "Job", "milestone": "Milestone",
                                "signed": st.column_config.TextColumn("Amount"),
                                "note": "Note"})
