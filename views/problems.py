"""
Problem management: find and remove the root cause behind repeat incidents.

Life cycle: New → Assess → Root Cause Analysis → Fix in Progress → Resolved → Closed.
A problem with a known cause and a workaround is a Known Error, published as a
knowledge article so the service desk can fix incidents faster. Resolving the problem
resolves every linked open incident (a business rule).
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui
from views.changes import new_change_dialog


@st.dialog("New problem", width="large")
def new_problem_dialog():
    title = st.text_input("Problem statement *", placeholder="e.g. Laptops lose Wi-Fi after waking from sleep")
    description = st.text_area("Description")
    c1, c2 = st.columns(2)
    priority = c1.selectbox("Priority", rules.PRIORITIES, index=2)
    group = c2.selectbox("Assignment group", rules.GROUP_NAMES)
    cis = itsm.get_cis()
    ci_id = c1.selectbox("Configuration item", [None] + cis["id"].tolist(),
                         format_func=lambda i: "— none —" if i is None else cis.set_index("id").loc[i, "name"])
    if st.button("Create", type="primary", width="stretch"):
        if not title.strip():
            st.error("Enter a problem statement.")
            return
        pid = itsm.add_problem(title.strip(), description.strip(), priority, group, st.session_state["agent"], ci_id=ci_id)
        ui.flash(f"{rules.number('problem', pid)} created")
        ui.open_problem(pid)
        st.rerun()


@st.dialog("Link incidents", width="large")
def link_dialog(p):
    tickets = db.get_tickets()
    candidates = tickets[tickets["problem_id"].isna()]
    if pd.notna(p.ci_id):
        candidates = candidates.sort_values("ci_id", key=lambda s: s != p.ci_id)
    picked = st.multiselect("Incidents", candidates["id"].tolist(),
                            format_func=lambda i: f"{db.ticket_number(i)} · {candidates.set_index('id').loc[i, 'title']}")
    if st.button("Link", type="primary", width="stretch"):
        for tid in picked:
            itsm.link_incident_to_problem(int(tid), int(p.id), st.session_state["agent"])
        ui.flash(f"{len(picked)} incident(s) linked")
        st.rerun()


def save(problem_id, version):
    s = st.session_state
    v = lambda f: s[f"prb_{f}_{problem_id}_{version}"]  # noqa: E731
    changed = itsm.update_problem(problem_id, s["agent"], state=v("state"), assignment_group=v("group"),
                                  assigned_to=v("assigned"), priority=v("priority"), root_cause=v("cause").strip(),
                                  workaround=v("workaround").strip(), fix_notes=v("fix").strip(),
                                  known_error=int(v("known")))
    ui.flash("Problem updated" if changed else "Nothing changed", "✅" if changed else "ℹ️")


def publish_kb(problem_id):
    kb_id = itsm.publish_known_error_article(problem_id, st.session_state["agent"])
    ui.flash(f"Known error article {itsm.kb_number(kb_id)} published", "📘")


def problem_list():
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("🔍 Problems")
    if button.button("➕ New problem", type="primary", width="stretch"):
        new_problem_dialog()
    st.caption("Problems find and fix the root cause behind repeat incidents. Known errors carry a workaround for the desk.")
    problems = itsm.get_problems()
    tickets = db.get_tickets()
    linked = tickets.groupby("problem_id").size()
    open_linked = tickets[tickets["status"].isin(rules.OPEN_STATUSES)].groupby("problem_id").size()

    c = st.columns(4)
    c[0].metric("Open problems", int(problems["state"].isin(rules.PROBLEM_OPEN).sum()))
    c[1].metric("Known errors", int(((problems["known_error"] == 1) & problems["state"].isin(rules.PROBLEM_OPEN)).sum()))
    c[2].metric("Incidents linked to open problems", int(open_linked.reindex(
        problems[problems["state"].isin(rules.PROBLEM_OPEN)]["id"]).fillna(0).sum()))
    c[3].metric("Resolved (all time)", int(problems["state"].isin(["Resolved", "Closed"]).sum()))

    view = st.segmented_control("View", ["Open", "Known errors", "All"], default="Open", key="prb_view",
                                label_visibility="collapsed") or "Open"
    shown = problems
    if view == "Open":
        shown = problems[problems["state"].isin(rules.PROBLEM_OPEN)]
    elif view == "Known errors":
        shown = problems[problems["known_error"] == 1]
    ui.clickable_table(pd.DataFrame({
        "Number": shown["id"].map(lambda i: rules.number("problem", i)),
        "Priority": shown["priority"].map(ui.priority_text),
        "Problem statement": shown["title"],
        "State": shown["state"],
        "Known error": shown["known_error"].map({1: "✅ Yes", 0: ""}),
        "Assignment group": shown["assignment_group"],
        "Assigned to": shown["assigned_to"],
        "Incidents": shown["id"].map(linked).fillna(0).astype(int),
        "Opened": shown["created_at"].map(ui.time_ago),
    }), shown["id"], ui.open_problem, key="tbl_problems", height=ui.table_height(len(shown)))


def detail(problem_id):
    p = itsm.get_problem(problem_id)
    if p is None:
        st.session_state["open_problem"] = None
        st.rerun()
    pid = int(p.id)
    ui.back_button("Back to problems", "open_problem")
    st.title(f"{rules.number('problem', pid)} · {p.title}")
    st.markdown(f"{ui.priority_badge(p.priority)} {ui.state_badge(p.state)} "
                + (ui.badge("Known error", "red") if p.known_error else "")
                + f" :gray[opened {ui.time_ago(p.created_at)}]")
    ui.stage_bar(rules.PROBLEM_STATES, p.state)

    b = st.columns(5)
    if b[0].button("🔗 Link incidents", width="stretch"):
        link_dialog(p)
    if pd.isna(p.kb_id) and (p.workaround or p.root_cause):
        b[1].button("📘 Publish known error", on_click=publish_kb, args=(pid,), width="stretch")
    if pd.isna(p.change_id) and b[2].button("🔁 Raise change for fix", width="stretch"):
        new_change_dialog(problem=p)

    tickets = db.tickets_with_sla()
    linked = tickets[tickets["problem_id"] == pid]
    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            ui.section_label("Description")
            st.write(p.description or "—")
        with st.container(border=True):
            ui.section_label("Investigation")
            version = int(p.updated_at.timestamp())
            k = lambda f: f"prb_{f}_{pid}_{version}"  # noqa: E731
            f1, f2, f3 = st.columns(3)
            f1.selectbox("State", rules.PROBLEM_STATES, index=rules.PROBLEM_STATES.index(p.state), key=k("state"))
            group = f2.selectbox("Assignment group", rules.GROUP_NAMES, index=rules.GROUP_NAMES.index(p.assignment_group),
                                 key=k("group"))
            people = ["Unassigned"] + db.group_members(group)
            f3.selectbox("Assigned to", people, index=people.index(p.assigned_to) if p.assigned_to in people else 0,
                         key=k("assigned"))
            f1.selectbox("Priority", rules.PRIORITIES, index=rules.PRIORITIES.index(p.priority), key=k("priority"))
            f2.checkbox("Known error", value=bool(p.known_error), key=k("known"),
                        help="Root cause known and a workaround exists, but no permanent fix yet.")
            st.text_area("Root cause", value=p.root_cause or "", key=k("cause"), placeholder="Why does this happen? (5 whys)")
            st.text_area("Workaround", value=p.workaround or "", key=k("workaround"),
                         placeholder="How can the service desk get users working in the meantime?")
            st.text_area("Permanent fix", value=p.fix_notes or "", key=k("fix"))
            st.caption("Setting the state to **Resolved** resolves every linked open incident automatically.")
            st.button("Save", type="primary", on_click=save, args=(pid, version))
        with st.container(border=True):
            ui.section_label(f"Linked incidents ({len(linked)})")
            ui.clickable_table(pd.DataFrame({
                "Number": linked["id"].map(db.ticket_number), "Caller": linked["requester"],
                "State": linked["status"], "Opened": linked["created_at"].map(ui.time_ago)}),
                linked["id"], ui.open_ticket, key="tbl_prb_inc", height=ui.table_height(len(linked), 300))
        with st.container(border=True):
            ui.section_label("History")
            ui.timeline(db.get_activity("problem", pid))

    with side:
        with st.container(border=True):
            ui.section_label("Related")
            if pd.notna(p.ci_id):
                st.button(f"🧩 {db.ci_name(p.ci_id)}", key="prb_ci", type="tertiary", on_click=ui.open_ci,
                          args=(int(p.ci_id),))
            if pd.notna(p.change_id):
                c = itsm.get_change(p.change_id)
                st.button(f"🔁 {rules.number('change', c.id)} · {c.title} ({c.state})", key="prb_chg", type="tertiary",
                          on_click=ui.open_change, args=(int(c.id),))
            if pd.notna(p.kb_id):
                st.button(f"📘 {itsm.kb_number(p.kb_id)} known error article", key="prb_kb", type="tertiary",
                          on_click=ui.open_kb, args=(int(p.kb_id),))
            if pd.isna(p.ci_id) and pd.isna(p.change_id) and pd.isna(p.kb_id):
                st.caption("Nothing linked yet.")
        with st.container(border=True):
            ui.section_label("Impact so far")
            st.metric("Linked incidents", len(linked))
            if len(linked):
                hours = ((linked["resolved_at"].fillna(pd.Timestamp(rules.now())) - linked["created_at"])
                         .dt.total_seconds() / 3600).sum()
                st.caption(f"≈ {hours:,.0f} hours of users affected · {linked['requester'].nunique()} different people")


def render():
    if st.session_state.get("open_problem"):
        detail(st.session_state["open_problem"])
    else:
        problem_list()
