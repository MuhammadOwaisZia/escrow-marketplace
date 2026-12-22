"""Look and feel: CSS, small HTML components and the chart template."""
from __future__ import annotations

import html
from datetime import datetime

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# --------------------------------------------------------------------------
# Colours
# --------------------------------------------------------------------------
PRIMARY = "#4F46E5"
INK = "#0F172A"
MUTED = "#64748B"
# Chart series (validated categorical order: blue, orange, aqua)
SERIES = {"deposit": "#257de0", "refund": "#f47230", "release": "#00b894"}

STATUS_STYLE = {
    # escrow / milestone
    "pending":     ("#F1F5F9", "#475569", "Pending"),
    "funded":      ("#EEF2FF", "#4338CA", "Funded"),
    "submitted":   ("#FEF3C7", "#92400E", "Submitted"),
    "released":    ("#DCFCE7", "#166534", "Released"),
    "refunded":    ("#FFEDD5", "#9A3412", "Refunded"),
    "disputed":    ("#FEE2E2", "#991B1B", "Disputed"),
    # jobs
    "open":        ("#E0F2FE", "#075985", "Open"),
    "in_progress": ("#EEF2FF", "#4338CA", "In progress"),
    "completed":   ("#DCFCE7", "#166534", "Completed"),
    "cancelled":   ("#F1F5F9", "#475569", "Cancelled"),
    # bids / disputes
    "accepted":    ("#DCFCE7", "#166534", "Accepted"),
    "rejected":    ("#F1F5F9", "#64748B", "Rejected"),
    "withdrawn":   ("#F1F5F9", "#64748B", "Withdrawn"),
    "resolved":    ("#DCFCE7", "#166534", "Resolved"),
    # roles
    "client":      ("#E0F2FE", "#075985", "Client"),
    "freelancer":  ("#F3E8FF", "#6B21A8", "Freelancer"),
    "arbitrator":  ("#FEF3C7", "#92400E", "Arbitrator"),
    "admin":       ("#0F172A", "#FFFFFF", "Admin"),
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {
    font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif !important;
}
.block-container { padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1240px; }
h1, h2, h3 { letter-spacing: -0.02em; color: #0F172A; }
[data-testid="stSidebar"] { background: #0F172A; }
[data-testid="stSidebar"] * { color: #E2E8F0; }
[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] { border-radius: 10px; margin: 1px 0; }
[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover { background: rgba(255,255,255,.06); }
[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] { background: rgba(99,102,241,.25); }
[data-testid="stSidebar"] [data-baseweb="select"] > div { background: #1E293B; border-color: #334155; }
[data-testid="stSidebar"] [data-baseweb="select"] * { color: #F8FAFC !important; }
[data-testid="stSidebar"] hr { border-color: #1E293B; }
[data-testid="stSidebarNavSeparator"] { border-color: #1E293B; }
header[data-testid="stHeader"] { background: transparent; }

/* Cards */
.eh-card { background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 16px; padding: 18px 20px;
           box-shadow: 0 1px 2px rgba(15,23,42,.04); }
.eh-kpi { display: flex; flex-direction: column; gap: 6px; height: 100%; }
.eh-kpi .label { font-size: 12.5px; font-weight: 600; color: #64748B; text-transform: uppercase; letter-spacing: .04em;
                 display: flex; align-items: center; gap: 8px; }
.eh-kpi .icon { width: 28px; height: 28px; border-radius: 8px; display: inline-flex; align-items: center;
                justify-content: center; font-size: 15px; }
.eh-kpi .value { font-size: 28px; font-weight: 800; color: #0F172A; letter-spacing: -0.03em; line-height: 1.1; }
.eh-kpi .sub { font-size: 13px; color: #64748B; }

/* Page header */
.eh-hero { padding: 4px 0 18px 0; }
.eh-hero .eyebrow { font-size: 12px; font-weight: 700; color: #4F46E5; letter-spacing: .08em; text-transform: uppercase; }
.eh-hero h1 { font-size: 32px; font-weight: 800; margin: 2px 0 4px 0; padding: 0; }
.eh-hero p { color: #64748B; font-size: 15.5px; margin: 0; }

/* Badges and chips */
.eh-badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
            line-height: 18px; white-space: nowrap; }
.eh-chip { display: inline-block; padding: 2px 9px; margin: 2px 4px 2px 0; border-radius: 6px; font-size: 12px;
           background: #F1F5F9; color: #334155; border: 1px solid #E2E8F0; }

/* Job / item cards */
.eh-item-title { font-size: 17px; font-weight: 700; color: #0F172A; margin: 0 0 2px 0; }
.eh-meta { color: #64748B; font-size: 13px; }
.eh-money { font-weight: 800; font-size: 20px; color: #0F172A; letter-spacing: -0.02em; }
.eh-money small { font-size: 12px; color: #64748B; font-weight: 500; }

/* Escrow stepper */
.eh-steps { display: flex; align-items: center; gap: 0; margin: 8px 0 4px 0; }
.eh-step { display: flex; align-items: center; gap: 6px; font-size: 12px; color: #94A3B8; font-weight: 600; white-space: nowrap; }
.eh-dot { width: 22px; height: 22px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
          font-size: 11px; background: #F1F5F9; color: #94A3B8; border: 2px solid #E2E8F0; }
.eh-step.done .eh-dot { background: #4F46E5; border-color: #4F46E5; color: #fff; }
.eh-step.done { color: #334155; }
.eh-step.current .eh-dot { background: #fff; border-color: #4F46E5; color: #4F46E5; box-shadow: 0 0 0 4px rgba(79,70,229,.12); }
.eh-step.current { color: #4F46E5; }
.eh-step.bad .eh-dot { background: #DC2626; border-color: #DC2626; color: #fff; }
.eh-step.bad { color: #B91C1C; }
.eh-step.warn .eh-dot { background: #EA580C; border-color: #EA580C; color: #fff; }
.eh-step.warn { color: #C2410C; }
.eh-bar { flex: 1; height: 2px; background: #E2E8F0; margin: 0 8px; min-width: 18px; }
.eh-bar.done { background: #4F46E5; }

/* Brand */
.eh-brand { display: flex; align-items: center; gap: 10px; padding: 4px 4px 14px 4px; }
.eh-logo { width: 36px; height: 36px; border-radius: 10px; background: linear-gradient(135deg,#6366F1,#22C55E);
           display: flex; align-items: center; justify-content: center; font-size: 19px; }
.eh-brand b { font-size: 17px; color: #F8FAFC; letter-spacing: -0.01em; }
.eh-brand span { display: block; font-size: 11.5px; color: #94A3B8; }
.eh-wallet { background: linear-gradient(135deg,#312E81 0%,#4F46E5 60%,#6366F1 100%); border-radius: 14px;
             padding: 14px 16px; margin: 10px 0 6px 0; }
.eh-wallet .t { font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: #C7D2FE; font-weight: 700; }
.eh-wallet .v { font-size: 24px; font-weight: 800; color: #fff; letter-spacing: -0.02em; }
.eh-avatar { width: 40px; height: 40px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
             font-weight: 700; font-size: 14px; color: #fff; flex-shrink: 0; }
.eh-person { display: flex; gap: 10px; align-items: center; }
.eh-person .n { font-weight: 700; color: #0F172A; font-size: 14.5px; }
.eh-person .s { font-size: 12.5px; color: #64748B; }
[data-testid="stSidebar"] .eh-person .n { color: #F8FAFC; }
[data-testid="stSidebar"] .eh-person .s { color: #94A3B8; }

.eh-empty { text-align: center; padding: 38px 10px; color: #64748B; border: 1.5px dashed #CBD5E1; border-radius: 16px; }
.eh-empty .e { font-size: 30px; }
.eh-quote { border-left: 3px solid #E2E8F0; padding: 2px 0 2px 12px; color: #334155; font-size: 14px; margin: 6px 0; }
.eh-pass { background: #DCFCE7; color: #166534; border-radius: 12px; padding: 12px 16px; font-weight: 700; }
.eh-fail { background: #FEE2E2; color: #991B1B; border-radius: 12px; padding: 12px 16px; font-weight: 700; }
.eh-log { font-family: 'JetBrains Mono', ui-monospace, Menlo, Consolas, monospace; font-size: 13px; background: #0F172A;
          color: #E2E8F0; border-radius: 12px; padding: 14px 16px; line-height: 1.7; }
.eh-log .err { color: #FCA5A5; } .eh-log .ok { color: #86EFAC; }
div[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 16px; }
.stButton > button { border-radius: 10px; font-weight: 600; }
[data-testid="stMetricValue"] { font-weight: 800; }
[data-testid="stSidebarHeader"] img { height: 2.4rem; max-width: 100%; }
.eh-stat .k { font-size: 12px; color: #64748B; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; }
.eh-stat .v { font-size: 20px; font-weight: 800; color: #0F172A; letter-spacing: -0.02em; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def money(x, decimals: int = 2) -> str:
    try:
        return f"${float(x):,.{decimals}f}"
    except (TypeError, ValueError):
        return "$0.00"


def short_money(x) -> str:
    x = float(x or 0)
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"${x / div:,.1f}{suf}"
    return f"${x:,.0f}"


def ago(ts) -> str:
    if ts is None:
        return ""
    now = datetime.now(ts.tzinfo) if getattr(ts, "tzinfo", None) else datetime.now()
    s = (now - ts).total_seconds()
    if s < 60:
        return "just now"
    for div, unit in ((86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if s >= div:
            return f"{int(s // div)}{unit} ago"
    return ""


def badge(status) -> str:
    bg, fg, label = STATUS_STYLE.get(str(status), ("#F1F5F9", "#475569", str(status).title()))
    return f'<span class="eh-badge" style="background:{bg};color:{fg}">{esc(label)}</span>'


def chips(items) -> str:
    return "".join(f'<span class="eh-chip">{esc(i)}</span>' for i in (items or []))


AVATAR_COLORS = ["#4F46E5", "#0EA5E9", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6", "#EC4899", "#14B8A6"]


def avatar(name: str, size: int = 40) -> str:
    parts = (name or "?").split()
    initials = (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()
    color = AVATAR_COLORS[sum(map(ord, name or "")) % len(AVATAR_COLORS)]
    return (f'<span class="eh-avatar" style="background:{color};width:{size}px;height:{size}px;'
            f'font-size:{int(size * .36)}px">{esc(initials)}</span>')


def person(name: str, sub: str = "", size: int = 40) -> str:
    return (f'<div class="eh-person">{avatar(name, size)}<div><div class="n">{esc(name)}</div>'
            f'<div class="s">{sub}</div></div></div>')


def header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    st.markdown(f'<div class="eh-hero"><div class="eyebrow">{esc(eyebrow)}</div><h1>{esc(title)}</h1>'
                f'<p>{esc(subtitle)}</p></div>', unsafe_allow_html=True)


def kpi(label: str, value: str, sub: str = "", icon: str = "", tint: str = "#EEF2FF") -> str:
    ic = f'<span class="icon" style="background:{tint}">{icon}</span>' if icon else ""
    return (f'<div class="eh-card eh-kpi"><div class="label">{ic}{esc(label)}</div>'
            f'<div class="value">{esc(value)}</div><div class="sub">{sub}</div></div>')


def stat(label: str, value: str) -> str:
    return f'<div class="eh-stat"><div class="k">{esc(label)}</div><div class="v">{esc(value)}</div></div>'


def kpi_row(cards: list[str]) -> None:
    cols = st.columns(len(cards))
    for c, html_ in zip(cols, cards):
        c.markdown(html_, unsafe_allow_html=True)


def empty(text: str, emoji: str = "🗂️") -> None:
    st.markdown(f'<div class="eh-empty"><div class="e">{emoji}</div>{esc(text)}</div>', unsafe_allow_html=True)


def stepper(status: str) -> str:
    """Escrow progress: Created -> Funded -> Delivered -> Paid (with refund / dispute branches)."""
    steps = ["Created", "Funded", "Delivered", "Paid"]
    reached = {"pending": 0, "funded": 1, "submitted": 2, "released": 3, "disputed": 3, "refunded": 1}[status]
    out = []
    for i, label in enumerate(steps):
        cls, mark = "", str(i + 1)
        if i < reached or (i == reached and status == "released"):
            cls, mark = "done", "✓"
        elif i == reached:
            cls = "current"
        if status == "refunded" and i == 3:
            cls, mark, label = "warn", "↩", "Refunded"
        if status == "disputed" and i == 3:
            cls, mark, label = "bad", "!", "In dispute"
        if i:
            out.append(f'<div class="eh-bar {"done" if i <= reached and status != "refunded" else ""}"></div>')
        out.append(f'<div class="eh-step {cls}"><span class="eh-dot">{mark}</span>{label}</div>')
    return f'<div class="eh-steps">{"".join(out)}</div>'


# --------------------------------------------------------------------------
# Flash messages that survive st.rerun()
# --------------------------------------------------------------------------
def flash(msg: str, kind: str = "success") -> None:
    st.session_state["_flash"] = (msg, kind)


def show_flash() -> None:
    f = st.session_state.pop("_flash", None)
    if f:
        msg, kind = f
        st.toast(msg, icon="✅" if kind == "success" else "⚠️")


# --------------------------------------------------------------------------
# Plotly template
# --------------------------------------------------------------------------
def _template() -> go.layout.Template:
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family="Inter, system-ui, sans-serif", size=13, color="#334155"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=8, r=8, t=76, b=8),
        xaxis=dict(showgrid=False, linecolor="#CBD5E1", ticks="", zeroline=False),
        yaxis=dict(gridcolor="#EEF2F7", zeroline=False, ticks=""),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, title=None, font=dict(size=12.5)),
        hoverlabel=dict(bgcolor="#0F172A", font_color="#F8FAFC", bordercolor="#0F172A"),
        title=dict(font=dict(size=15, color="#0F172A"), x=0, xanchor="left", y=0.97, yanchor="top", yref="container", pad=dict(l=8)),
    )
    return t


pio.templates["escrowhub"] = _template()
pio.templates.default = "plotly_white+escrowhub"
