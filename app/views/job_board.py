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
PAGE = 12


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


def _bid_form(user: dict, job) -> None:
    with st.form(f"bid_{job.job_id}", border=False):
        amt = st.number_input("Your price (USD)", min_value=1.0, value=float(job.budget), step=10.0)
        prop = st.text_area("Why you?", placeholder="Relevant experience, approach, timeline ...", height=110)
        if st.form_submit_button("Send proposal", type="primary", width="stretch"):
            ok, res = db.call("CALL sp_place_bid(%s,%s,%s,%s,NULL)", (user["user_id"], int(job.job_id), amt, prop))
            if ok:
                ui.flash(f"Proposal sent for “{job.title}”")
                st.rerun()
            else:
                st.error(res)


def render() -> None:
    user = st.session_state.user
    is_freelancer = user["role"] == "freelancer"
    ui.header("Find work" if is_freelancer else "Job board",
              "Search open jobs by keyword, skills and budget." + (" Send a proposal in one click." if is_freelancer else ""),
              "Marketplace")

    if "board_page" not in st.session_state:
        st.session_state.board_page = 0

    def reset_page():
        st.session_state.board_page = 0

    with st.container(border=True):
        c1, c2, c3 = st.columns([1.4, 1.6, 1])
        kw = c1.text_input("Keyword", placeholder="dashboard, API, logo ...", on_change=reset_page)
        default_sk = []
        if is_freelancer:
            mine = db.scalar("SELECT skills FROM freelancer WHERE user_id = %s", (user["user_id"],)) or []
            default_sk = [s for s in mine if s in SKILLS][:1]
        sk = c2.multiselect("Skills (all required)", SKILLS, default=default_sk, on_change=reset_page)
        cat = c3.selectbox("Category", ["All categories", *CATEGORIES], on_change=reset_page)
        c4, c5 = st.columns([2, 1])
        budget = c4.slider("Budget (USD)", 0, 5000, (0, 5000), step=50, on_change=reset_page)
        sort = c5.selectbox("Sort by", ["Newest", "Highest budget", "Fewest bids"], on_change=reset_page)

    page = st.session_state.board_page
    jobs, ms = _search(kw.strip(), sk, cat, budget, sort, page)
    has_more = len(jobs) > PAGE
    jobs = jobs.head(PAGE)

    my_bids = set()
    if is_freelancer and not jobs.empty:
        my_bids = set(db.df("SELECT job_id FROM bid WHERE freelancer_id = %s AND job_id = ANY(%s)",
                            (user["user_id"], [int(x) for x in jobs.job_id])).job_id)

    st.caption(f"Page {page + 1} · query ran in **{ms:.1f} ms** using the GIN / trigram indexes")

    if jobs.empty:
        ui.empty("No open jobs match these filters. Try fewer skills or a wider budget.", "🔎")
        return

    cols = st.columns(2)
    for i, job in enumerate(jobs.itertuples()):
        with cols[i % 2], st.container(border=True):
            top_l, top_r = st.columns([3, 1.1])
            top_l.markdown(f'<div class="eh-item-title">{ui.esc(job.title)}</div>'
                           f'<div class="eh-meta">{ui.esc(job.company_name or job.client_name)} · {ui.esc(job.category)} · '
                           f'posted {ui.ago(job.posted_at)}</div>', unsafe_allow_html=True)
            top_r.markdown(f'<div style="text-align:right"><div class="eh-money">{ui.money(job.budget, 0)}</div>'
                           f'<div class="eh-meta">fixed price</div></div>', unsafe_allow_html=True)
            st.markdown(f'<div style="margin:6px 0 4px">{ui.chips(job.required_skills)}</div>'
                        f'<div class="eh-meta">{int(job.bid_count)} proposal{"s" if job.bid_count != 1 else ""} · Job #{job.job_id}</div>',
                        unsafe_allow_html=True)
            if is_freelancer:
                if job.job_id in my_bids:
                    st.button("✓ Proposal sent", key=f"sent_{job.job_id}", disabled=True, width="stretch")
                else:
                    with st.popover("Send a proposal", width="stretch"):
                        _bid_form(user, job)

    p1, p2, p3 = st.columns([1, 2, 1])
    if p1.button("← Previous", disabled=page == 0, width="stretch"):
        st.session_state.board_page -= 1
        st.rerun()
    if p3.button("Next →", disabled=not has_more, width="stretch"):
        st.session_state.board_page += 1
        st.rerun()
