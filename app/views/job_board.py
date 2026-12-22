"""Job board: search open jobs; freelancers place bids."""
from __future__ import annotations

import streamlit as st

import db
import ui

SKILLS = ["Python", "SQL", "PostgreSQL", "React", "Node.js", "Django", "Flutter", "UI/UX", "Figma",
          "Data Analysis", "Machine Learning", "DevOps", "AWS", "Docker", "WordPress", "SEO",
          "Copywriting", "Video Editing", "Java", "C#", "PHP", "Laravel", "Kotlin", "Swift",
          "Excel", "Power BI", "Tableau", "Go", "TypeScript", "Shopify"]
CATEGORIES = ["Web Development", "Mobile Apps", "Design", "Data & AI", "DevOps & Cloud", "Writing", "Marketing"]
PAGE = 10


def _search(keyword: str, skills: list[str], category: str, budget: tuple[int, int], sort: str, page: int):
    where = ["j.status = 'open'"]
    params: dict = {}
    if keyword:
        where.append("j.title ILIKE %(kw)s")           # served by the trigram GIN index
        params["kw"] = f"%{keyword}%"
    if skills:
        where.append("j.required_skills @> %(skills)s")  # served by the GIN index on the array
        params["skills"] = skills
    if category != "All categories":
        where.append("j.category = %(cat)s")
        params["cat"] = category
    where.append("j.budget BETWEEN %(lo)s AND %(hi)s")
    params.update(lo=budget[0], hi=budget[1], limit=PAGE + 1, offset=page * PAGE)
    order = {"Newest": "j.posted_at DESC", "Highest budget": "j.budget DESC", "Fewest bids": "bid_count, j.posted_at DESC"}[sort]
    sql = f"""
        SELECT j.job_id, j.title, j.description, j.category, j.required_skills, j.budget, j.posted_at,
               c.full_name AS client_name, c.company_name,
               (SELECT count(*) FROM bid b WHERE b.job_id = j.job_id) AS bid_count
        FROM job j JOIN client c ON c.user_id = j.client_id
        WHERE {' AND '.join(where)}
        ORDER BY {order}
        LIMIT %(limit)s OFFSET %(offset)s"""
    return db.timed_df(sql, params)


@st.dialog("Place a bid")
def bid_dialog(user: dict, job_id: int, title: str, budget: float) -> None:
    st.markdown(f"**{title}**  \nClient's budget: **{ui.money(budget, 0)}**")
    with st.form("bid_form", border=False):
        amt = st.number_input("Your price (USD)", min_value=1.0, value=float(budget), step=10.0)
        msg = st.text_area("Message to the client", placeholder="Your experience, how you'll do it, when you'll finish ...",
                           height=120)
        if st.form_submit_button("Submit bid", type="primary", width="stretch"):
            ok, res = db.call("CALL sp_place_bid(%s,%s,%s,%s,NULL)", (user["user_id"], job_id, amt, msg))
            if ok:
                ui.flash(f"Your bid on “{title}” was sent")
                st.rerun()
            else:
                st.error(res)


def render() -> None:
    user = st.session_state.user
    is_freelancer = user["role"] == "freelancer"
    ui.header("Find work" if is_freelancer else "Job board",
              "Pick a job and press Place a bid." if is_freelancer else "All open jobs on the marketplace.")

    if "board_page" not in st.session_state:
        st.session_state.board_page = 0

    def reset_page():
        st.session_state.board_page = 0

    c1, c2, c3 = st.columns([1.3, 1.5, 0.9])
    kw = c1.text_input("Search", placeholder="e.g. dashboard, API, logo", on_change=reset_page)
    default_sk = []
    if is_freelancer:
        mine = db.scalar("SELECT skills FROM freelancer WHERE user_id = %s", (user["user_id"],)) or []
        default_sk = [s for s in mine if s in SKILLS][:1]
    sk = c2.multiselect("Skills", SKILLS, default=default_sk, on_change=reset_page)
    sort = c3.selectbox("Sort by", ["Newest", "Highest budget", "Fewest bids"], on_change=reset_page)
    with st.expander("More filters"):
        f1, f2 = st.columns(2)
        cat = f1.selectbox("Category", ["All categories", *CATEGORIES], on_change=reset_page)
        budget = f2.slider("Budget (USD)", 0, 5000, (0, 5000), step=50, on_change=reset_page)

    page = st.session_state.board_page
    jobs, ms = _search(kw.strip(), sk, cat, budget, sort, page)
    has_more = len(jobs) > PAGE
    jobs = jobs.head(PAGE)

    my_bids = set()
    if is_freelancer and not jobs.empty:
        my_bids = set(db.df("SELECT job_id FROM bid WHERE freelancer_id = %s AND job_id = ANY(%s)",
                            (user["user_id"], [int(x) for x in jobs.job_id])).job_id)

    if jobs.empty:
        ui.empty("No open jobs match. Try fewer skills or another search word.", "🔎")
        return
    st.caption(f"Page {page + 1} · search took {ms:.0f} ms")

    for job in jobs.itertuples():
        with st.container(border=True):
            left, right = st.columns([4, 1.3], vertical_alignment="center")
            n = int(job.bid_count)
            left.markdown(f'<div class="eh-item-title">{ui.esc(job.title)}</div>'
                          f'<div class="eh-meta">{ui.esc(job.company_name or job.client_name)} · {ui.esc(job.category)} · '
                          f'posted {ui.ago(job.posted_at)} · {n} bid{"s" if n != 1 else ""}</div>'
                          f'<div style="margin-top:8px">{ui.chips(job.required_skills)}</div>', unsafe_allow_html=True)
            with right:
                st.markdown(f'<div class="eh-money" style="text-align:right">{ui.money(job.budget, 0)}</div>'
                            f'<div class="eh-meta" style="text-align:right;margin-bottom:8px">budget</div>',
                            unsafe_allow_html=True)
                if is_freelancer:
                    if job.job_id in my_bids:
                        st.button("✓ Bid sent", key=f"sent_{job.job_id}", disabled=True, width="stretch")
                    elif st.button("Place a bid", key=f"bid_{job.job_id}", type="primary", width="stretch"):
                        bid_dialog(user, int(job.job_id), job.title, float(job.budget))

    p1, _, p3 = st.columns([1, 2, 1])
    if p1.button("← Previous", disabled=page == 0, width="stretch"):
        st.session_state.board_page -= 1
        st.rerun()
    if p3.button("Next →", disabled=not has_more, width="stretch"):
        st.session_state.board_page += 1
        st.rerun()
