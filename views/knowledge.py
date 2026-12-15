"""
Knowledge management: articles go Draft → Review → Published → Retired.
Agents write and submit; the knowledge manager (the admin in this demo) reviews and publishes.
Views and helpful ratings show which articles work.
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui


@st.dialog("New article", width="large")
def new_article_dialog():
    title = st.text_input("Title *")
    category = st.selectbox("Category", rules.KB_CATEGORIES)
    body = st.text_area("Article (Markdown supported: **bold**, 1. lists)", height=240)
    if st.button("Save as draft", type="primary", width="stretch"):
        if not title.strip() or not body.strip():
            st.error("Title and article text are required.")
            return
        kb_id = itsm.add_article(title.strip(), category, body.strip(), st.session_state["agent"])
        ui.flash(f"{itsm.kb_number(kb_id)} saved as draft")
        ui.open_kb(kb_id)
        st.rerun()


def set_state(kb_id, state):
    itsm.update_article(kb_id, st.session_state["agent"], state=state)
    ui.flash(f"{itsm.kb_number(kb_id)} → {state}")


def save_edit(kb_id, version):
    s = st.session_state
    changed = itsm.update_article(kb_id, s["agent"], title=s[f"kbt_{kb_id}_{version}"].strip(),
                                  category=s[f"kbc_{kb_id}_{version}"], body=s[f"kbb_{kb_id}_{version}"].strip())
    ui.flash("Article saved" if changed else "Nothing changed")


def article_list():
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("📘 Knowledge")
    if button.button("➕ New article", type="primary", width="stretch"):
        new_article_dialog()
    arts = itsm.get_articles()
    pub = arts[arts["state"] == "Published"]
    c = st.columns(4)
    c[0].metric("Published", len(pub))
    c[1].metric("Waiting for review", int((arts["state"] == "Review").sum()))
    c[2].metric("Total views", f"{int(pub['views'].sum()):,}")
    rated = pub["helpful_yes"].sum() + pub["helpful_no"].sum()
    c[3].metric("Rated helpful", f"{pub['helpful_yes'].sum() / rated * 100:.0f}%" if rated else "—")
    view = st.segmented_control("State", ["All"] + rules.KB_STATES, default="All", key="kb_state",
                                label_visibility="collapsed") or "All"
    q = st.text_input("Search", placeholder="🔍 Search articles…", label_visibility="collapsed", key="kb_q")
    shown = arts if view == "All" else arts[arts["state"] == view]
    if q:
        shown = shown[(shown["title"] + " " + shown["body"]).str.contains(q, case=False, regex=False)]
    total = shown["helpful_yes"] + shown["helpful_no"]
    ui.clickable_table(pd.DataFrame({
        "Number": shown["id"].map(itsm.kb_number), "Title": shown["title"], "Category": shown["category"],
        "State": shown["state"], "Author": shown["author"], "Views": shown["views"],
        "Helpful": (shown["helpful_yes"] / total.where(total > 0) * 100).round(0),
        "Updated": shown["updated_at"].dt.strftime("%d %b %Y")}),
        shown["id"], ui.open_kb, key="tbl_kb", height=ui.table_height(len(shown)),
        column_config={"Helpful": st.column_config.ProgressColumn("Helpful", min_value=0, max_value=100, format="%d%%")})


def detail(kb_id):
    a = itsm.get_article(kb_id)
    if a is None:
        st.session_state["open_kb"] = None
        st.rerun()
    kid = int(a.id)
    agent = st.session_state["agent"]
    is_admin = "admin" in rules.roles_for(agent)
    ui.back_button("Back to knowledge", "open_kb")
    st.title(f"{itsm.kb_number(kid)} · {a.title}")
    st.markdown(f"{ui.state_badge(a.state)} {ui.badge(a.category, 'gray')} :gray[by {a.author} · "
                f"updated {a.updated_at:%d %b %Y} · {int(a.views)} views · 👍 {int(a.helpful_yes)} 👎 {int(a.helpful_no)}]")
    ui.stage_bar(rules.KB_STATES, a.state)
    b = st.columns(4)
    if a.state == "Draft":
        b[0].button("📤 Submit for review", on_click=set_state, args=(kid, "Review"), type="primary", width="stretch")
    if a.state == "Review":
        b[0].button("✅ Approve and publish", on_click=set_state, args=(kid, "Published"), type="primary",
                    width="stretch", disabled=not is_admin, help=None if is_admin else "Only the knowledge manager (admin) publishes")
        b[1].button("↩️ Send back to draft", on_click=set_state, args=(kid, "Draft"), width="stretch")
    if a.state == "Published":
        b[0].button("🗄️ Retire", on_click=set_state, args=(kid, "Retired"), width="stretch")
    if a.state == "Retired":
        b[0].button("♻️ Republish", on_click=set_state, args=(kid, "Published"), width="stretch")

    main, side = st.columns([2, 1], gap="large")
    with main:
        tab_read, tab_edit = st.tabs(["📖 Article", "✏️ Edit"])
        with tab_read:
            with st.container(border=True):
                st.markdown(a.body)
        with tab_edit:
            version = int(a.updated_at.timestamp())
            st.text_input("Title", value=a.title, key=f"kbt_{kid}_{version}")
            st.selectbox("Category", rules.KB_CATEGORIES, index=rules.KB_CATEGORIES.index(a.category),
                         key=f"kbc_{kid}_{version}")
            st.text_area("Article", value=a.body, height=260, key=f"kbb_{kid}_{version}")
            st.button("Save", type="primary", on_click=save_edit, args=(kid, version))
        with st.container(border=True):
            ui.section_label("History")
            ui.timeline(db.get_activity("kb", kid))
    with side:
        with st.container(border=True):
            ui.section_label("Used on")
            tickets = db.get_tickets()
            used = tickets[tickets["kb_id"] == kid]
            probs = itsm.get_problems()
            probs = probs[probs["kb_id"] == kid]
            for p in probs.itertuples():
                st.button(f"🔍 {rules.number('problem', p.id)} · {p.title}", key=f"kbp_{p.id}", type="tertiary",
                          on_click=ui.open_problem, args=(p.id,))
            for t in used.itertuples():
                st.button(f"🎫 {db.ticket_number(t.id)} · {t.title}", key=f"kbt_{t.id}", type="tertiary",
                          on_click=ui.open_ticket, args=(t.id,))
            if pd.notna(a.ci_id):
                st.button(f"🧩 {db.ci_name(a.ci_id)}", key="kb_ci", type="tertiary", on_click=ui.open_ci,
                          args=(int(a.ci_id),))
            if probs.empty and used.empty and pd.isna(a.ci_id):
                st.caption("Not linked to any record.")


def render():
    if st.session_state.get("open_kb"):
        detail(st.session_state["open_kb"])
    else:
        article_list()
