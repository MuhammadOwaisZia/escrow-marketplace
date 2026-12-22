"""Overview: platform-wide escrow numbers and charts."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

import db
import ui


@st.cache_data(ttl=30, show_spinner=False)
def _summary():
    return db.one("SELECT * FROM v_escrow_summary")


@st.cache_data(ttl=60, show_spinner=False)
def _monthly():
    return db.df("""
        SELECT date_trunc('month', created_at)::date AS month,
               replace(tableoid::regclass::text, '_payment', '') AS kind,   -- inheritance: which child table
               sum(amount)::float AS total, count(*) AS n
        FROM payment
        WHERE created_at >= date_trunc('month', now()) - interval '11 months' AND created_at <= now()
        GROUP BY 1, 2 ORDER BY 1""")


@st.cache_data(ttl=60, show_spinner=False)
def _top():
    return db.df("""
        SELECT f.full_name, f.rating, t.earned::float AS earned, t.n
        FROM (SELECT freelancer_id, sum(amount) AS earned, count(*) AS n FROM release_payment
              WHERE created_at > now() - interval '12 months'
              GROUP BY freelancer_id ORDER BY earned DESC LIMIT 8) t
        JOIN freelancer f ON f.user_id = t.freelancer_id ORDER BY t.earned""")


@st.cache_data(ttl=60, show_spinner=False)
def _categories():
    return db.df("""SELECT category, count(*) AS n FROM job WHERE status = 'open'
                    GROUP BY 1 ORDER BY 2""")


def render() -> None:
    user = st.session_state.user
    parts = user["full_name"].split()
    # "Muhammad Owais Zia" -> "Owais": skip a leading Muhammad, as people are usually called by their second name
    first = parts[1] if len(parts) > 2 and parts[0].lower() in ("muhammad", "mohammad", "mohammed") else parts[0]
    ui.header(f"Welcome back, {first}", "Every payment on EscrowHub is held safely until the work is approved.",
              "Overview")

    s = _summary()
    ui.kpi_row([
        ui.kpi("Held in escrow", ui.short_money(s["held_in_escrow"]), "Funded, waiting for approval", "🔒", "#EEF2FF"),
        ui.kpi("Paid to freelancers", ui.short_money(s["total_released"]), "Released from escrow, all time", "💸", "#DCFCE7"),
        ui.kpi("Refunded to clients", ui.short_money(s["total_refunded"]), "Returned from escrow, all time", "↩️", "#FFEDD5"),
        ui.kpi("Open jobs", f"{s['open_jobs']:,}", f"{s['active_jobs']:,} in progress · {s['open_disputes']:,} disputes", "📌", "#E0F2FE"),
    ])
    st.write("")

    left, right = st.columns([1.65, 1])
    with left, st.container(border=True):
        m = _monthly()
        fig = go.Figure()
        names = {"deposit": "Deposits into escrow", "release": "Released to freelancers", "refund": "Refunded to clients"}
        for kind in ("deposit", "release", "refund"):
            d = m[m.kind == kind]
            fig.add_trace(go.Scatter(
                x=d.month, y=d.total, name=names[kind], mode="lines+markers",
                line=dict(color=ui.SERIES[kind], width=2), marker=dict(size=8, line=dict(width=2, color="#fff")),
                customdata=d.n, hovertemplate="%{x|%b %Y}<br><b>$%{y:,.0f}</b> · %{customdata:,} payments<extra>" + names[kind] + "</extra>"))
        fig.update_layout(title="Money through escrow, last 12 months", height=360, hovermode="x unified",
                          yaxis=dict(tickprefix="$", tickformat="~s"))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with right, st.container(border=True):
        t = _top()
        fig = go.Figure(go.Bar(
            x=t.earned, y=t.full_name, orientation="h", marker=dict(color="#257de0", cornerradius=4),
            text=[ui.short_money(v) for v in t.earned], textposition="outside", cliponaxis=False,
            customdata=t[["n", "rating"]], hovertemplate="<b>%{y}</b><br>$%{x:,.0f} from %{customdata[0]} milestones"
                                                         "<br>Rating %{customdata[1]}<extra></extra>"))
        fig.update_layout(title="Top earners, last 12 months", height=360, showlegend=False,
                          xaxis=dict(visible=False), yaxis=dict(gridcolor="rgba(0,0,0,0)"), margin=dict(r=40))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    c1, c2 = st.columns([1, 1.65])
    with c1, st.container(border=True):
        c = _categories()
        fig = go.Figure(go.Bar(x=c.n, y=c.category, orientation="h", marker=dict(color="#257de0", cornerradius=4),
                               text=c.n.map("{:,}".format), textposition="outside", cliponaxis=False,
                               hovertemplate="<b>%{y}</b><br>%{x:,} open jobs<extra></extra>"))
        fig.update_layout(title="Open jobs by category", height=320, showlegend=False,
                          xaxis=dict(visible=False), margin=dict(r=40))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with c2, st.container(border=True):
        st.markdown("**How escrow keeps both sides safe**")
        st.markdown(ui.stepper("submitted"), unsafe_allow_html=True)
        st.markdown("""
1. **Client funds a milestone.** Money leaves the client's wallet and is locked in escrow.
2. **Freelancer delivers.** The milestone is marked as submitted.
3. **Client approves → release.** The freelancer is paid. A row lock makes sure this can happen only once.
4. **Something wrong?** Either side opens a dispute and an arbitrator decides: release or refund.
5. **Client silent for 7 days?** The auto-release job pays the freelancer.
""")
        st.caption("Every step is a stored procedure, and every money movement is written to the audit log by a trigger.")
