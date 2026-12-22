"""Look and feel: CSS, small HTML components and the chart template."""
from __future__ import annotations

import html
from datetime import datetime

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# --------------------------------------------------------------------------
# Colours: clean and light, one green accent
# --------------------------------------------------------------------------
PRIMARY = "#108A00"
INK = "#1F2328"
MUTED = "#5E6670"
HEADING = "#0F172A"
BG = "#FFFFFF"
# Chart series (validated categorical order: blue, orange, aqua)
SERIES = {"deposit": "#257de0", "refund": "#f47230", "release": "#00b894"}

STATUS_STYLE = {
    # escrow / milestone
    "pending":     ("#F1F3F5", "#495057", "Not funded"),
    "funded":      ("#E7F0FF", "#1D4ED8", "Funded"),
    "submitted":   ("#FFF4DB", "#8A5300", "Delivered"),
    "released":    ("#E6F4E2", "#0B6B00", "Paid"),
    "refunded":    ("#FFEBDD", "#9A3412", "Refunded"),
    "disputed":    ("#FDE7E7", "#A61B1B", "In dispute"),
    # jobs
    "open":        ("#E7F0FF", "#1D4ED8", "Open"),
    "in_progress": ("#E6F4E2", "#0B6B00", "In progress"),
    "completed":   ("#F1F3F5", "#495057", "Completed"),
    "cancelled":   ("#F1F3F5", "#495057", "Cancelled"),
    # bids / disputes
    "accepted":    ("#E6F4E2", "#0B6B00", "Accepted"),
    "rejected":    ("#F1F3F5", "#5E6670", "Not chosen"),
    "withdrawn":   ("#F1F3F5", "#5E6670", "Withdrawn"),
    "resolved":    ("#E6F4E2", "#0B6B00", "Resolved"),
    # roles
    "client":      ("#E7F0FF", "#1D4ED8", "Client"),
    "freelancer":  ("#E6F4E2", "#0B6B00", "Freelancer"),
    "arbitrator":  ("#FFF4DB", "#8A5300", "Arbitrator"),
    "admin":       ("#1F2328", "#FFFFFF", "Admin"),
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {
    font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif !important;
}
.block-container { padding-top: 2rem; padding-bottom: 4rem; max-width: 1180px; }
h1, h2, h3, h4 { color: #1F2328; letter-spacing: -0.01em; }
p, li, label, .stMarkdown { font-size: 17px; }
[data-testid="stSidebar"] { border-right: 1px solid #E3E6E8; }
[data-testid="stSidebarNavLink"] { border-radius: 8px; padding: 6px 10px; }
[data-testid="stSidebarNavLink"] span { font-size: 16.5px !important; }
[data-testid="stSidebarNavLink"][aria-current="page"] { background: #E6F4E2; }
[data-testid="stSidebarNavLink"][aria-current="page"] span { color: #0B6B00 !important; font-weight: 600; }
[data-testid="stSidebarHeader"] img { height: 2.3rem; max-width: 100%; }
header[data-testid="stHeader"] { background: transparent; }
.stButton > button, .stFormSubmitButton > button, [data-testid="stPopover"] button { font-size: 16px; font-weight: 600; min-height: 2.75rem; }
[data-testid="stCaptionContainer"], .stCaption { font-size: 15px !important; }
[data-baseweb="tab"] p { font-size: 16.5px !important; }
[data-testid="stExpander"] summary p { font-size: 16.5px; font-weight: 600; }

/* Cards */
.eh-card { background: #FFFFFF; border: 1px solid #E3E6E8; border-radius: 12px; padding: 18px 20px; }
.eh-kpi { display: flex; flex-direction: column; gap: 4px; height: 100%; }
.eh-kpi .label { font-size: 15px; font-weight: 500; color: #5E6670; }
.eh-kpi .value { font-size: 30px; font-weight: 700; color: #1F2328; line-height: 1.15; }
.eh-kpi .sub { font-size: 14.5px; color: #5E6670; }

/* Page header */
.eh-hero { padding: 0 0 14px 0; }
.eh-hero h1 { font-size: 34px; font-weight: 700; margin: 0 0 6px 0; padding: 0; }
.eh-hero p { color: #5E6670; font-size: 18px; margin: 0; }

/* Badges and chips */
.eh-badge { display: inline-block; padding: 3px 12px; border-radius: 999px; font-size: 14px; font-weight: 600;
            line-height: 20px; white-space: nowrap; }
.eh-chip { display: inline-block; padding: 3px 11px; margin: 3px 6px 3px 0; border-radius: 999px; font-size: 14px;
           background: #F1F3F5; color: #343A40; }

/* Items */
.eh-item-title { font-size: 20px; font-weight: 600; color: #1F2328; margin: 0 0 4px 0; }
.eh-meta { color: #5E6670; font-size: 15px; }
.eh-money { font-weight: 700; font-size: 22px; color: #1F2328; }

/* Escrow stepper */
.eh-steps { display: flex; align-items: center; margin: 6px 0; }
.eh-step { display: flex; align-items: center; gap: 6px; font-size: 14.5px; color: #8A9199; font-weight: 500; white-space: nowrap; }
.eh-dot { width: 24px; height: 24px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
          font-size: 12px; background: #fff; color: #8A9199; border: 2px solid #D9DEE3; }
.eh-step.done .eh-dot { background: #108A00; border-color: #108A00; color: #fff; }
.eh-step.done { color: #1F2328; }
.eh-step.current .eh-dot { border-color: #108A00; color: #108A00; }
.eh-step.current { color: #0B6B00; font-weight: 600; }
.eh-step.bad .eh-dot { background: #C62828; border-color: #C62828; color: #fff; }
.eh-step.bad { color: #A61B1B; font-weight: 600; }
.eh-step.warn .eh-dot { background: #D9480F; border-color: #D9480F; color: #fff; }
.eh-step.warn { color: #9A3412; font-weight: 600; }
.eh-bar { flex: 1; height: 2px; background: #D9DEE3; margin: 0 8px; min-width: 16px; }
.eh-bar.done { background: #108A00; }

/* People and wallet */
.eh-avatar { width: 40px; height: 40px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
             font-weight: 600; font-size: 14px; color: #fff; flex-shrink: 0; }
.eh-person { display: flex; gap: 12px; align-items: center; }
.eh-person .n { font-weight: 600; color: #1F2328; font-size: 16.5px; }
.eh-person .s { font-size: 14.5px; color: #5E6670; }
.eh-wallet { background: #E6F4E2; border-radius: 12px; padding: 14px 16px; margin: 12px 0 6px 0; }
.eh-wallet .t { font-size: 14px; color: #0B6B00; font-weight: 600; }
.eh-wallet .v { font-size: 26px; font-weight: 700; color: #1F2328; }
.eh-wallet .h { font-size: 14px; color: #5E6670; margin-top: 2px; }
.eh-stat .k { font-size: 14.5px; color: #5E6670; }
.eh-stat .v { font-size: 21px; font-weight: 700; color: #1F2328; }

.eh-empty { text-align: center; padding: 36px 10px; color: #5E6670; font-size: 17px; border: 1.5px dashed #D9DEE3; border-radius: 12px; }
.eh-empty .e { font-size: 28px; }
.eh-quote { border-left: 3px solid #D9DEE3; padding: 2px 0 2px 12px; color: #343A40; font-size: 16px; margin: 8px 0; }
.eh-pass { background: #E6F4E2; color: #0B6B00; border-radius: 10px; padding: 14px 18px; font-weight: 600; font-size: 18px; }
.eh-fail { background: #FDE7E7; color: #A61B1B; border-radius: 10px; padding: 14px 18px; font-weight: 600; font-size: 18px; }
.eh-log { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 15px; background: #F7F8F7; border: 1px solid #E3E6E8;
          color: #1F2328; border-radius: 10px; padding: 14px 16px; line-height: 1.8; }
.eh-log .err { color: #A61B1B; font-weight: 600; } .eh-log .ok { color: #0B6B00; font-weight: 600; }
.eh-howto { background: #F7F8F7; border: 1px solid #E3E6E8; border-radius: 10px; padding: 14px 18px; font-size: 16px; color: #343A40; margin-bottom: 14px; }
.eh-howto b { color: #1F2328; }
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


AVATAR_COLORS = ["#108A00", "#1D4ED8", "#0E7490", "#B45309", "#7C3AED", "#BE185D", "#0B6B00", "#334155"]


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
    st.markdown(f'<div class="eh-hero"><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>', unsafe_allow_html=True)


def kpi(label: str, value: str, sub: str = "", icon: str = "", tint: str = "") -> str:
    """A number card. icon/tint are accepted but not shown, to keep the look plain."""
    return (f'<div class="eh-card eh-kpi"><div class="label">{esc(label)}</div>'
            f'<div class="value">{esc(value)}</div><div class="sub">{sub}</div></div>')


def stat(label: str, value: str) -> str:
    return f'<div class="eh-stat"><div class="k">{esc(label)}</div><div class="v">{esc(value)}</div></div>'


def kpi_row(cards: list[str]) -> None:
    cols = st.columns(len(cards))
    for c, html_ in zip(cols, cards):
        c.markdown(html_, unsafe_allow_html=True)


def howto(text: str) -> None:
    """A short 'how to use this' box. Text may contain <b>."""
    st.markdown(f'<div class="eh-howto">{text}</div>', unsafe_allow_html=True)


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
        font=dict(family="Inter, system-ui, sans-serif", size=15, color="#343A40"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=8, r=8, t=76, b=8),
        xaxis=dict(showgrid=False, linecolor="#D9DEE3", ticks="", zeroline=False),
        yaxis=dict(gridcolor="#EEF0F2", zeroline=False, ticks=""),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, title=None, font=dict(size=14.5)),
        hoverlabel=dict(bgcolor="#1F2328", font_color="#FFFFFF", bordercolor="#1F2328", font_size=15),
        title=dict(font=dict(size=18, color="#1F2328"), x=0, xanchor="left", y=0.97, yanchor="top", yref="container", pad=dict(l=8)),
    )
    return t


pio.templates["escrowhub"] = _template()
pio.templates.default = "plotly_white+escrowhub"
