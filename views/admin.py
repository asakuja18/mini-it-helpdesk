"""
Admin console (admin role only): the configuration that drives the rest of the system.
Users and roles, assignment groups, assignment rules, SLA definitions, the service
catalog designer, the email outbox, scheduled jobs and the system log.
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui


def users():
    staff = db.get_staff()
    people = sorted(set(staff["name"]) | set(rules.AGENTS))
    rows = []
    for p in people:
        person = db.get_person(p)
        rows.append({"User": p, "Department": person["department"] if person is not None else "IT",
                     "Roles": ", ".join(rules.roles_for(p)), "Groups": ", ".join(db.groups_of(p)) or "—",
                     "Manager": (person["manager"] if person is not None else "Zara Ahmed") or "—"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=ui.table_height(len(rows)))
    st.caption("Roles: " + " · ".join(f"**{k}** = {v}" for k, v in rules.ROLE_INFO.items()))


def groups():
    g = db.get_groups()
    t = db.get_tickets()
    workload = t[t["status"].isin(rules.OPEN_STATUSES)].groupby("assignment_group").size()
    for row in g.itertuples():
        with st.container(border=True):
            a, b = st.columns([2, 3])
            a.markdown(f"**{row.name}**  \n:gray[Manager: {row.manager} · {int(workload.get(row.name, 0))} open incidents]")
            key = f"grp_{row.name}"
            b.multiselect("Members", rules.AGENTS, default=row.members, key=key, label_visibility="collapsed")
            if set(st.session_state[key]) != set(row.members):
                if b.button("Save members", key=f"save_{key}"):
                    db.set_group_members(row.name, st.session_state[key], st.session_state["agent"])
                    ui.flash(f"{row.name} updated")
                    st.rerun()


def sla():
    st.caption("Edit the targets and press Save. Every SLA in the system recalculates from these.")
    df = db.get_sla_definitions()
    edited = st.data_editor(df, hide_index=True, disabled=["priority"], key="sla_editor", column_config={
        "priority": "Priority",
        "response_minutes": st.column_config.NumberColumn("Response (minutes)", min_value=1, step=5),
        "resolution_hours": st.column_config.NumberColumn("Resolution (hours)", min_value=0.5, step=0.5)})
    if st.button("Save SLA definitions", type="primary"):
        db.save_sla_definitions(edited, st.session_state["agent"])
        ui.flash("SLA definitions saved")
        st.rerun()
    st.markdown("**Assignment rules** (category → group)")
    st.dataframe(pd.DataFrame({"Category": list(rules.CATEGORY_GROUP), "Assignment group": list(rules.CATEGORY_GROUP.values())}),
                 hide_index=True)
    st.markdown("**Priority matrix**")
    st.dataframe(rules.priority_matrix_table(), hide_index=True)


def catalog():
    cat = itsm.get_catalog(active_only=False)
    for c in cat.itertuples():
        with st.container(border=True):
            a, b = st.columns([5, 1], vertical_alignment="center")
            a.markdown(f"{c.icon} **{c.name}** · {c.category} · {'$' + format(c.price, ',.0f') if c.price else 'Free'} · "
                       f"{'needs approval' if c.needs_approval else 'no approval'}  \n"
                       f":gray[Questions: {', '.join(v[0] for v in c.variables)} · Tasks: "
                       f"{' → '.join(t[0] + ' (' + t[1] + ')' for t in c.tasks)}]")
            key = f"cat_active_{c.id}"
            b.toggle("Active", value=bool(c.active), key=key, on_change=lambda i=c.id, k=key: itsm.set_catalog_active(
                i, st.session_state[k], st.session_state["agent"]))

    st.subheader("Design a new catalog item")
    with st.form("new_item", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Item name *")
        category = c2.selectbox("Category", rules.CATALOG_CATEGORIES)
        icon = c3.text_input("Icon (emoji)", value="📦")
        description = st.text_input("Description")
        c4, c5, c6 = st.columns(3)
        price = c4.number_input("Price ($)", 0.0, 10000.0, 0.0, 10.0)
        days = c5.number_input("Delivery (days)", 0, 30, 2)
        approval = c6.checkbox("Needs manager approval")
        st.markdown("**Questions to ask** (one per line: `Label | select | option1, option2` or `Label | text`)")
        variables = st.text_area("Questions", value="Reason | text", label_visibility="collapsed")
        st.markdown("**Fulfilment tasks, in order** (one per line: `Task | Group`)")
        tasks = st.text_area("Tasks", value="Fulfil the request | Service Desk", label_visibility="collapsed")
        if st.form_submit_button("Publish item", type="primary"):
            try:
                vars_ = []
                for line in filter(None, map(str.strip, variables.splitlines())):
                    parts = [p.strip() for p in line.split("|")]
                    kind = parts[1] if len(parts) > 1 else "text"
                    opts = [o.strip() for o in parts[2].split(",")] if kind == "select" else None
                    vars_.append((parts[0], kind, opts))
                tasks_ = [tuple(p.strip() for p in line.split("|")) for line in filter(None, map(str.strip, tasks.splitlines()))]
                assert name.strip() and tasks_ and all(len(t) == 2 and t[1] in rules.GROUP_NAMES for t in tasks_)
            except (AssertionError, IndexError):
                st.error("Check the item name, and that each task line ends with a valid group: "
                         + ", ".join(rules.GROUP_NAMES))
            else:
                itsm.add_catalog_item(name.strip(), category, icon, description, price, days, approval, vars_, tasks_,
                                      st.session_state["agent"])
                ui.flash(f"'{name}' is now in the Service Portal")
                st.rerun()


def outbox():
    n = db.get_notifications(limit=300)
    who = st.selectbox("Recipient", ["Everyone"] + sorted(n["recipient"].unique()), key="outbox_who")
    if who != "Everyone":
        n = n[n["recipient"] == who]
    st.caption("Every email the system would send. Real ServiceNow sends these through its email server.")
    st.dataframe(pd.DataFrame({"Sent": n["at"].map(ui.short_time), "To": n["recipient"], "Subject": n["subject"],
                               "Body": n["body"]}), hide_index=True, width="stretch", height=ui.table_height(len(n), 520))


def jobs():
    with st.container(border=True):
        st.markdown("**Auto-close resolved incidents**  \n:gray[Closes incidents resolved more than "
                    f"{rules.AUTO_CLOSE_HOURS} hours ago. Runs daily at 1:00 am.]")
        if st.button("▶️ Run now"):
            n = db.run_auto_close()
            ui.flash(f"Auto-close finished: {n} incident(s) closed")
            st.rerun()
    with st.container(border=True):
        st.markdown("**SLA breach check**  \n:gray[Emails the group manager about breached open incidents. Runs every 15 min.]")
        if st.button("▶️ Run now", key="sla_job"):
            t = db.tickets_with_sla()
            breached = t[t["status"].isin(rules.OPEN_STATUSES) & (t["sla"] == "Breached")]
            managers = db.get_groups().set_index("name")["manager"]
            for row in breached.itertuples():
                db.notify(managers[row.assignment_group], f"SLA breached: {db.ticket_number(row.id)}", row.title,
                          "ticket", row.id)
            ui.flash(f"SLA check finished: {len(breached)} breach email(s) sent")
            st.rerun()


def system_log():
    entity = st.selectbox("Table", ["All", "ticket", "problem", "change", "ritm", "kb", "ci", "asset", "checklist",
                                     "staff", "group", "sla", "catalog"], key="log_entity")
    log = db.get_recent_activity(400, None if entity == "All" else entity)
    st.dataframe(pd.DataFrame({"When": log["at"].map(ui.short_time), "Table": log["entity"],
                               "Record": [ui.record_label(e, i) for e, i in zip(log["entity"], log["entity_id"])],
                               "User": log["actor"], "What": log["message"]}),
                 hide_index=True, width="stretch", height=520)


def render():
    if "admin" not in rules.roles_for(st.session_state["agent"]):
        st.error("You need the admin role to open the Admin console.")
        return
    st.title("⚙️ Admin console")
    tabs = st.tabs(["👤 Users & roles", "👥 Assignment groups", "⏱️ SLAs & rules", "🛒 Catalog designer",
                    "✉️ Email outbox", "⏰ Scheduled jobs", "📜 System log"])
    for tab, fn in zip(tabs, [users, groups, sla, catalog, outbox, jobs, system_log]):
        with tab:
            fn()
