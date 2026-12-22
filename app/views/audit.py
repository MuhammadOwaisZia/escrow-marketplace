"""Audit log: every money movement and status change, written by triggers."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import db
import ui

ICON = {"deposit": "🔒", "release_payment": "💸", "refund": "↩️", "milestone": "🎯", "dispute": "⚖️",
        "job": "📌", "bid": "✉️", "client": "👛", "freelancer": "👛", "users": "👛"}


def _summary(row) -> str:
    new, old = row.new_value or {}, row.old_value or {}
    t = row.table_name
    if t in ("client", "freelancer", "users") and "wallet_balance" in new:
        a, b = float(old.get("wallet_balance", 0)), float(new["wallet_balance"])
        return f"Wallet {ui.money(a)} → {ui.money(b)} ({'+' if b >= a else '−'}{ui.money(abs(b - a))})"
    if t == "deposit":
        return f"{ui.money(new.get('amount'))} moved into escrow for milestone #{new.get('milestone_id')}"
    if t == "release_payment":
        return f"{ui.money(new.get('amount'))} released to freelancer #{new.get('freelancer_id')} (milestone #{new.get('milestone_id')})"
    if t == "refund":
        return f"{ui.money(new.get('amount'))} refunded to client #{new.get('client_id')}: {new.get('reason')}"
    if "status" in new and row.action == "UPDATE":
        return f"Status {old.get('status')} → {new.get('status')}"
    if row.action == "INSERT":
        return f"Created: {new.get('title') or new.get('reason') or ''}"
    return ", ".join(f"{k}: {v}" for k, v in list(new.items())[:3])


def _who(name, uid) -> str:
    if pd.isna(uid):
        return "—"
    uid = int(uid)
    return "system job" if uid == 0 else f"{name or 'user'} (#{uid})"


def render() -> None:
    ui.header("Audit log", "Written by triggers inside PostgreSQL. Nobody, not even the app, can edit or delete it.",
              "Oversight")

    tables = ["All", "deposit", "release_payment", "refund", "milestone", "dispute", "job", "bid", "client", "freelancer"]
    c1, c2, c3, c4 = st.columns([1.2, 1, 1, 1])
    table = c1.selectbox("Table", tables)
    action = c2.selectbox("Action", ["All", "INSERT", "UPDATE", "DELETE"])
    who = c3.number_input("By user ID", min_value=0, step=1, value=None, placeholder="anyone")
    record = c4.number_input("Record ID", min_value=0, step=1, value=None, placeholder="any")

    where, params = ["true"], {}
    if table != "All":
        where.append("table_name = %(t)s"); params["t"] = table  # noqa: E702
    if action != "All":
        where.append("action = %(a)s"); params["a"] = action  # noqa: E702
    if who is not None:
        where.append("app_user_id = %(w)s"); params["w"] = who  # noqa: E702
    if record is not None:
        where.append("record_id = %(r)s"); params["r"] = record  # noqa: E702

    rows = db.df(f"""SELECT a.log_id, a.changed_at, a.table_name, a.record_id, a.action, a.old_value, a.new_value,
                            a.app_user_id, a.db_user, a.txid, u.full_name
                     FROM audit_log a LEFT JOIN users u ON u.user_id = a.app_user_id
                     WHERE {' AND '.join(where)} ORDER BY a.log_id DESC LIMIT 300""", params)
    total = db.scalar("SELECT count(*) FROM audit_log")
    st.caption(f"{total:,} entries in total · showing the newest {len(rows)}")
    if rows.empty:
        ui.empty("No entries match.", "🔍")
        return

    view = rows.copy()
    view["what"] = [f"{ICON.get(r.table_name, '•')} {_summary(r)}" for r in rows.itertuples()]
    view["who"] = [_who(n, u) for n, u in zip(view.full_name, view.app_user_id)]
    sel = st.dataframe(view[["log_id", "changed_at", "table_name", "action", "record_id", "what", "who", "txid"]],
                       hide_index=True, width="stretch", height=460, on_select="rerun", selection_mode="single-row",
                       column_config={"log_id": st.column_config.NumberColumn("#", format="%d"),
                                      "changed_at": st.column_config.DatetimeColumn("When", format="D MMM YYYY, HH:mm:ss"),
                                      "table_name": "Table", "action": "Action",
                                      "record_id": st.column_config.NumberColumn("Record", format="%d"),
                                      "what": st.column_config.TextColumn("What happened", width="large"),
                                      "who": "By", "txid": st.column_config.NumberColumn("Transaction", format="%d")})
    picked = sel.selection.rows if sel and sel.selection else []
    if picked:
        r = rows.iloc[picked[0]]
        st.markdown(f"#### Entry #{r.log_id} · {r.action} on `{r.table_name}`")
        a, b = st.columns(2)
        a.markdown("**Before**")
        a.code(json.dumps(r.old_value, indent=2, default=str) if r.old_value else "—", language="json")
        b.markdown("**After**")
        b.code(json.dumps(r.new_value, indent=2, default=str) if r.new_value else "—", language="json")
        same_tx = db.df("SELECT table_name, action, record_id FROM audit_log WHERE txid = %s ORDER BY log_id", (int(r.txid),))
        st.caption(f"Same transaction ({len(same_tx)} changes, committed together): " +
                   " · ".join(f"{t.action} {t.table_name} #{t.record_id}" for t in same_tx.itertuples()))
    else:
        st.caption("Select a row to see the full before/after values and everything else in the same transaction.")
