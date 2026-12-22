"""
EscrowHub: Streamlit front end for the escrow marketplace.

    streamlit run app/app.py

All business logic lives in PostgreSQL stored procedures (sql/02_procedures.sql).
This app only reads views and CALLs procedures.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

st.set_page_config(page_title="EscrowHub", page_icon="🛡️", layout="wide", initial_sidebar_state="expanded")

import db  # noqa: E402
import ui  # noqa: E402
from views import audit, db_lab, disputes, job_board, my_jobs, my_work, overview, wallet  # noqa: E402

ui.inject_css()
ASSETS = Path(__file__).parent / "assets"
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))

# ---------------------------------------------------------------------------
# Database check
# ---------------------------------------------------------------------------
err = db.check_connection()
if err:
    ui.header("Can't reach the database", "Start PostgreSQL, build the schema, then reload this page.", "Setup")
    st.code(err)
    st.markdown(f"""
The app is looking for: `{db.dsn()}`

1. Set your connection in `app/.streamlit/secrets.toml` (copy `secrets.toml.example`) or the `DATABASE_URL` environment variable.
2. Build the database: `python scripts/setup_db.py --dsn "<your connection string>"`
3. Reload this page.
""")
    st.stop()

if db.schema_version() < db.SCHEMA_VERSION:
    ui.header("Your database needs updating",
              "The app was updated, but the database still has the old tables. Rebuild it once and reload this page.")
    st.markdown("""
1. Stop the app in the terminal with **Ctrl+C**.
2. Go to the project folder and rebuild (about 10 seconds; it uses the password from `secrets.toml`):
""")
    st.code(f'cd "{Path(__file__).resolve().parents[1]}"\npython scripts\\setup_db.py', language="powershell")
    st.markdown("""
3. Start the app again: `cd app` then `streamlit run app.py`.
4. Take a fresh backup: `python scripts\\backup_db.py`.
""")
    st.stop()


# ---------------------------------------------------------------------------
# Sign in (demo: pick a user)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=60, show_spinner=False)
def demo_users():
    return db.df("""
        SELECT u.user_id, u.full_name, u.role::text AS role, u.email,
               coalesce(c.company_name, f.headline, initcap(u.role::text)) AS subtitle
        FROM users u
        LEFT JOIN client c     ON c.user_id = u.user_id
        LEFT JOIN freelancer f ON f.user_id = u.user_id
        WHERE u.email LIKE '%%@escrow.demo'
        ORDER BY array_position(ARRAY['client','freelancer','arbitrator','admin'], u.role::text), u.user_id""")


def load_user(uid: int) -> dict | None:
    return db.one("""
        SELECT u.user_id, u.full_name, u.role::text AS role, u.email, u.wallet_balance,
               coalesce(c.company_name, f.headline, initcap(u.role::text)) AS subtitle
        FROM users u
        LEFT JOIN client c     ON c.user_id = u.user_id
        LEFT JOIN freelancer f ON f.user_id = u.user_id
        WHERE u.user_id = %s""", (uid,))


users = demo_users()
labels = {int(r.user_id): r.full_name for r in users.itertuples()}  # role is shown on the card below

with st.sidebar:
    if "uid" not in st.session_state:
        st.session_state.uid = int(users.user_id.iloc[0])
    options = list(labels)
    if st.session_state.uid not in labels:
        options.append(st.session_state.uid)
    st.selectbox("Signed in as", options, key="uid",
                 format_func=lambda u: labels.get(u, f"User #{u}"))
    with st.expander("Sign in as any user ID"):
        other = st.number_input("User ID", min_value=1, step=1, value=None, label_visibility="collapsed",
                                placeholder="e.g. 5012")
        if st.button("Switch", width="stretch") and other:
            if load_user(int(other)):
                st.session_state.uid = int(other)
                st.rerun()
            else:
                st.error("No user with that ID")

user = load_user(st.session_state.uid)
if user is None:
    st.session_state.pop("uid")
    st.rerun()
st.session_state.user = user
role = user["role"]

with st.sidebar:
    role_label = ui.STATUS_STYLE[role][2]
    sub = role_label if user["subtitle"] == role_label else f'{role_label} · {ui.esc(user["subtitle"])}'
    st.markdown(ui.person(user["full_name"], sub), unsafe_allow_html=True)
    if role in ("client", "freelancer"):
        held = db.scalar("""SELECT coalesce(sum(m.amount),0) FROM milestone m JOIN job j USING (job_id)
                            WHERE m.status IN ('funded','submitted','disputed')
                              AND (j.client_id = %(u)s OR j.freelancer_id = %(u)s)""", {"u": user["user_id"]})
        st.markdown(f'<div class="eh-wallet"><div class="t">Wallet</div>'
                    f'<div class="v">{ui.money(user["wallet_balance"])}</div>'
                    f'<div class="h">{ui.money(held)} held in escrow</div></div>', unsafe_allow_html=True)

    st.caption("Switch user above to see the app as a client, a freelancer or an arbitrator.")

# ---------------------------------------------------------------------------
# Navigation depends on the role
# ---------------------------------------------------------------------------
P = {
    "overview": st.Page(overview.render, title="Overview", icon=":material/space_dashboard:", url_path="overview", default=True),
    "board":    st.Page(job_board.render, title="Find work" if role == "freelancer" else "Job board", icon=":material/travel_explore:", url_path="jobs"),
    "my_jobs":  st.Page(my_jobs.render, title="My jobs", icon=":material/work:", url_path="my-jobs"),
    "my_work":  st.Page(my_work.render, title="My contracts", icon=":material/handshake:", url_path="my-contracts"),
    "wallet":   st.Page(wallet.render, title="Wallet", icon=":material/account_balance_wallet:", url_path="wallet"),
    "disputes": st.Page(disputes.render, title="Disputes", icon=":material/gavel:", url_path="disputes"),
    "audit":    st.Page(audit.render, title="Audit log", icon=":material/policy:", url_path="audit"),
    "lab":      st.Page(db_lab.render, title="DB Lab", icon=":material/science:", url_path="lab"),
}
menus = {
    "client":     {"Marketplace": ["overview", "my_jobs", "board", "wallet"], "Database": ["lab"]},
    "freelancer": {"Marketplace": ["overview", "board", "my_work", "wallet"], "Database": ["lab"]},
    "arbitrator": {"Marketplace": ["overview", "disputes", "board"], "Oversight": ["audit"], "Database": ["lab"]},
    "admin":      {"Marketplace": ["overview", "board", "disputes"], "Oversight": ["audit"], "Database": ["lab"]},
}[role]
nav = st.navigation({section: [P[k] for k in keys] for section, keys in menus.items()})
ui.show_flash()
nav.run()
