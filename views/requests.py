"""
Requests (fulfilment side of the service catalog).

  REQ    - the order (one per checkout)
  RITM   - one requested item, with the answers the employee gave (variables)
  SCTASK - fulfilment tasks for IT teams, created one after another by the workflow

Stage: Waiting for approval → Fulfilment → Completed (or Rejected / Cancelled).
"""

import json

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui


def task_action(task_id, state=None, assign=False):
    agent = st.session_state["agent"]
    itsm.update_task(task_id, agent, state=state, assigned_to=agent if assign else None)
    ui.flash(f"{rules.number('task', task_id)} updated")


def answers_table(answers):
    return pd.DataFrame({"Question": list(answers), "Answer": [("Yes" if v is True else "No" if v is False else v or "—")
                                                               for v in answers.values()]})


def request_list():
    st.title("📦 Requests")
    st.caption("Fulfilment of what employees order in the Service Portal.")
    ritms = itsm.get_ritms()
    tasks = itsm.get_catalog_tasks()
    agent = st.session_state["agent"]
    my_groups = db.groups_of(agent)
    open_tasks = tasks[tasks["state"].isin(rules.TASK_OPEN)]
    mine = open_tasks[open_tasks["assignment_group"].isin(my_groups)]
    now = rules.now()

    c = st.columns(4)
    c[0].metric("Open requested items", int(ritms["state"].isin(rules.RITM_OPEN).sum()))
    c[1].metric("Waiting for approval", int((ritms["state"] == "Waiting for approval").sum()))
    c[2].metric("Tasks for my groups", len(mine))
    late = ritms[ritms["state"].isin(rules.RITM_OPEN) & (ritms["due_at"] < now)]
    c[3].metric("Past due date", len(late))

    tab_tasks, tab_items = st.tabs(["🧰 Catalog tasks (SCTASK)", "📦 Requested items (RITM)"])
    with tab_tasks:
        view = st.segmented_control("Tasks", ["My groups", "All open", "Closed"], default="My groups",
                                    key="task_view", label_visibility="collapsed") or "My groups"
        shown = {"My groups": mine, "All open": open_tasks,
                 "Closed": tasks[~tasks["state"].isin(rules.TASK_OPEN)]}[view]
        ui.clickable_table(pd.DataFrame({
            "Task": shown["id"].map(lambda i: rules.number("task", i)),
            "Item": shown["ritm_id"].map(lambda i: rules.number("ritm", i)),
            "What to do": shown["title"], "For": shown["requested_for"] + " · " + shown["item_name"],
            "Group": shown["assignment_group"], "Assigned to": shown["assigned_to"], "State": shown["state"],
            "Created": shown["created_at"].map(ui.time_ago)}),
            shown["ritm_id"], ui.open_ritm, key="tbl_tasks", height=ui.table_height(len(shown)))
    with tab_items:
        view = st.segmented_control("Items", ["Open", "Waiting for approval", "Completed", "All"], default="Open",
                                    key="ritm_view", label_visibility="collapsed") or "Open"
        shown = {"Open": ritms[ritms["state"].isin(rules.RITM_OPEN)],
                 "Waiting for approval": ritms[ritms["state"] == "Waiting for approval"],
                 "Completed": ritms[ritms["state"] == "Completed"], "All": ritms}[view].sort_values("created_at", ascending=False)
        ui.clickable_table(pd.DataFrame({
            "Number": shown["id"].map(lambda i: rules.number("ritm", i)),
            "Request": shown["request_id"].map(lambda i: rules.number("request", i)),
            "Item": shown["icon"] + " " + shown["item_name"], "Requested for": shown["requested_for"],
            "Stage": shown["state"], "Price": shown["price"].map(lambda p: f"${p:,.0f}"),
            "Due": shown["due_at"].map(lambda d: f"{d:%d %b}" + (" 🔴" if d < now else "")),
            "Opened": shown["created_at"].map(ui.time_ago)}),
            shown["id"], ui.open_ritm, key="tbl_ritms", height=ui.table_height(len(shown)))


def detail(ritm_id):
    r = itsm.get_ritm(ritm_id)
    if r is None:
        st.session_state["open_ritm"] = None
        st.rerun()
    rid = int(r.id)
    agent = st.session_state["agent"]
    ui.back_button("Back to requests", "open_ritm")
    st.title(f"{rules.number('ritm', rid)} · {r.icon} {r.item_name}")
    st.markdown(f"{ui.state_badge(r.state)} {ui.badge(rules.number('request', r.request_id), 'gray')} "
                f":gray[for {r.requested_for} · opened by {r.opened_by} {ui.time_ago(r.created_at)} · due {r.due_at:%a %d %b}]")
    flow = ["Waiting for approval", "Fulfilment", "Completed"] if r.needs_approval else ["Fulfilment", "Completed"]
    ui.stage_bar(flow + ([r.state] if r.state in ("Rejected", "Cancelled") else []), r.state)

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            ui.section_label("What was asked for")
            st.dataframe(answers_table(r.answers), hide_index=True, width="stretch")
        tasks = itsm.get_catalog_tasks()
        tasks = tasks[tasks["ritm_id"] == rid]
        with st.container(border=True):
            ui.section_label("Fulfilment tasks")
            total = len(json.loads(r.task_template))
            st.caption(f"Workflow: {total} step(s), created one after another. Step {min(len(tasks), total)} of {total}.")
            if tasks.empty:
                st.caption("No tasks yet: the first task is created once the item is approved.")
            for tk in tasks.itertuples():
                with st.container(border=True):
                    a, b = st.columns([3, 2], vertical_alignment="center")
                    a.markdown(f"**{rules.number('task', tk.id)} · {tk.title}**  \n"
                               f"{ui.state_badge(tk.state)} :gray[{tk.assignment_group} · {tk.assigned_to}]")
                    if tk.state in rules.TASK_OPEN:
                        x, y, z = b.columns(3)
                        if tk.assigned_to != agent:
                            x.button("🙋", key=f"tme_{tk.id}", help="Assign to me", on_click=task_action,
                                     args=(tk.id,), kwargs={"assign": True}, width="stretch")
                        if tk.state == "Open":
                            y.button("▶️", key=f"tst_{tk.id}", help="Start work", on_click=task_action,
                                     args=(tk.id, "Work in Progress"), width="stretch")
                        z.button("✅", key=f"tdn_{tk.id}", help="Close complete", type="primary", on_click=task_action,
                                 args=(tk.id, "Closed Complete"), width="stretch")
        with st.container(border=True):
            ui.section_label("History")
            ui.timeline(db.get_activity("ritm", rid))

    with side:
        with st.container(border=True):
            ui.section_label("Requested for")
            ui.person_link(r.requested_for, key="ritm_person")
            person = db.get_person(r.requested_for)
            if person is not None:
                st.markdown(f"{person.job_title} · {person.department}  \n:gray[Manager: {person.manager or '—'}]")
        with st.container(border=True):
            ui.section_label("Approvals")
            ap = itsm.get_approvals("ritm", rid)
            if ap.empty:
                st.caption("Not required.")
            for a in ap.itertuples():
                st.markdown(f"{ui.state_badge(a.state)} **{a.approver}**" + (f"  \n:gray[{a.comments}]" if a.comments else ""))
        with st.container(border=True):
            ui.section_label("Cost and delivery")
            st.markdown(f"**${r.price:,.0f}** · delivery target {r.due_at:%a %d %b}")
            if pd.notna(r.asset_id):
                a = db.get_assets().set_index("id").loc[int(r.asset_id)]
                st.button(f"{rules.ASSET_TYPE_ICONS[a.asset_type]} Created asset {a.asset_tag}", key="ritm_asset",
                          type="tertiary", on_click=ui.open_asset, args=(int(r.asset_id),))


def render():
    if st.session_state.get("open_ritm"):
        detail(st.session_state["open_ritm"])
    else:
        request_list()
