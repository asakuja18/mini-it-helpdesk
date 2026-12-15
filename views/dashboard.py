"""
Agent home (dashboard): my work, what needs attention, and the service desk at a glance.
Every number, bar and row can be clicked to drill down into the matching records.
"""

from datetime import timedelta

import altair as alt
import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui


def render():
    now = rules.now()
    agent = st.session_state["agent"]
    tickets = db.tickets_with_sla(now)
    assets = db.get_assets()
    checklists = db.get_checklists()
    changes = itsm.get_changes()
    tasks = itsm.get_catalog_tasks()
    approvals = itsm.get_approvals(approver=agent, state="Requested")

    open_t = tickets[tickets["status"].isin(rules.OPEN_STATUSES)]
    breached = open_t[open_t["sla"] == "Breached"]
    at_risk = open_t[open_t["sla"] == "At risk"]
    mine = open_t[open_t["assigned_to"] == agent]
    my_groups = db.groups_of(agent)
    my_tasks = tasks[tasks["state"].isin(rules.TASK_OPEN) & tasks["assignment_group"].isin(my_groups)]
    majors = tickets[tickets["major_state"].isin(["Proposed", "Accepted"])]
    week_changes = changes[(changes["state"].isin(["Scheduled", "Implement"])) &
                           (changes["planned_start"] <= now + timedelta(days=7))]

    greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"
    st.title(f"{greeting}, {agent.split()[0]} 👋")
    st.caption(f"Service desk overview · Perth time {now:%A %d %B, %I:%M %p} · your groups: {', '.join(my_groups) or '—'}")

    for m in majors.itertuples():
        st.markdown(f'<div class="mi-banner">🚨 <b>Major incident {m.major_state.lower()}:</b> '
                    f'{db.ticket_number(m.id)} · {m.title} ({ui.time_ago(m.created_at)})</div>', unsafe_allow_html=True)
        st.button(f"Open {db.ticket_number(m.id)} workbench →", key=f"dash_mi_{m.id}", type="tertiary",
                  on_click=ui.open_major, args=(m.id,))

    cols = st.columns(6)
    ui.kpi_card(cols[0], "Open incidents", len(open_t), f"{(open_t['assigned_to'] == 'Unassigned').sum()} unassigned",
                "kpi_open", ui.show_tickets)
    ui.kpi_card(cols[1], "Breached SLA", len(breached), f"{len(at_risk)} more at risk",
                "kpi_breached", ui.show_tickets, {"f_view": "Breached"})
    ui.kpi_card(cols[2], "Assigned to me", len(mine), "your open incidents",
                "kpi_mine", ui.show_tickets, {"f_view": "Assigned to me"})
    ui.kpi_card(cols[3], "Tasks for my groups", len(my_tasks), "catalog fulfilment",
                "kpi_tasks", ui.navigate, {"page": "requests", "open_ritm": None})
    ui.kpi_card(cols[4], "My approvals", len(approvals), "waiting for you",
                "kpi_appr", ui.navigate, {"page": "approvals"})
    ui.kpi_card(cols[5], "Changes in 7 days", len(week_changes), "scheduled or in progress",
                "kpi_chg", ui.navigate, {"page": "changes", "open_change": None})

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("🚨 Needs attention")
        st.caption("Open incidents that are breached or at risk, most overdue first.")
        urgent = pd.concat([breached, at_risk]).sort_values("hours_left")
        ui.clickable_table(pd.DataFrame({
            "Number": urgent["id"].map(db.ticket_number),
            "Priority": urgent["priority"].map(ui.priority_text),
            "Short description": urgent["title"],
            "Group": urgent["assignment_group"],
            "Assigned to": urgent["assigned_to"],
            "Time left": urgent["hours_left"].map(rules.format_hours),
        }), urgent["id"], ui.open_ticket, key="tbl_urgent", height=ui.table_height(len(urgent), 320))
    with right:
        st.subheader("📅 Upcoming changes")
        upcoming = changes[changes["state"].isin(["Authorize", "Scheduled", "Implement"])].sort_values("planned_start").head(6)
        if upcoming.empty:
            st.caption("Nothing scheduled.")
        for c in upcoming.itertuples():
            st.button(f"{rules.number('change', c.id)} · {c.title[:48]}  \n:gray[{c.state} · {ui.short_time(c.planned_start)}]",
                      key=f"dash_chg_{c.id}", type="tertiary", on_click=ui.open_change, args=(c.id,))

    st.divider()
    st.caption("👆 Click any bar to open the matching incidents or assets.")
    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        st.subheader("Open by priority")
        ui.clickable_bar_chart(
            ui.count_rows(open_t["priority"], rules.PRIORITIES), "priority", key="chart_priority",
            category_title=None, count_title="Incidents", colour_map=rules.PRIORITY_COLOURS,
            on_click=lambda bar: ui.show_tickets(f_priority=[bar["priority"]]))
    with c2:
        st.subheader("Open by assignment group")
        ui.clickable_bar_chart(
            ui.count_rows(open_t["assignment_group"], rules.GROUP_NAMES), "assignment_group", key="chart_group",
            category_title=None, count_title="Incidents", horizontal=True,
            on_click=lambda bar: ui.show_tickets(f_group=[bar["assignment_group"]]))
    with c3:
        st.subheader("Open by technician")
        ui.clickable_bar_chart(
            ui.count_rows(open_t["assigned_to"], rules.TECHNICIANS), "assigned_to", key="chart_tech",
            category_title=None, count_title="Incidents", horizontal=True,
            on_click=lambda bar: ui.show_tickets(f_tech=[bar["assigned_to"]]))

    c4, c5 = st.columns([3, 2], gap="large")
    with c5:
        st.subheader("Assets by status")
        asset_counts = assets.groupby(["status", "asset_type"]).size().reset_index(name="count")
        ui.clickable_bar_chart(
            asset_counts, "status", key="chart_assets", colour="asset_type",
            category_title=None, count_title="Assets", horizontal=True, height=200,
            on_click=lambda bar: ui.show_assets(a_status=[bar["status"]], a_type=[bar["asset_type"]]))
    with c4:
        st.subheader("Incidents opened vs resolved (last 7 days)")
        days = pd.date_range(end=pd.Timestamp(now).normalize(), periods=7, freq="D")
        created = tickets["created_at"].dt.normalize().value_counts()
        resolved_per_day = tickets["resolved_at"].dropna().dt.normalize().value_counts()
        trend = pd.DataFrame({
            "day": list(days) * 2,
            "count": [created.get(d, 0) for d in days] + [resolved_per_day.get(d, 0) for d in days],
            "type": ["Opened"] * 7 + ["Resolved"] * 7,
        })
        st.altair_chart(
            alt.Chart(trend, height=240).mark_line(point=True, strokeWidth=2).encode(
                x=alt.X("day:T", title=None, axis=alt.Axis(format="%a %d")),
                y=alt.Y("count:Q", title="Incidents", axis=alt.Axis(tickMinStep=1)),
                color=alt.Color("type:N", title=None, legend=alt.Legend(orient="bottom"),
                                scale=alt.Scale(range=["#257de0", "#00b894"])),
                tooltip=[alt.Tooltip("day:T", format="%a %d %b"), "type", "count"],
            ), width="stretch")

    st.divider()
    st.subheader("🕑 Recent activity")
    st.caption("Everything that happens is logged. Click a reference to open the record.")
    asset_tags = dict(zip(assets["id"], assets["asset_tag"]))
    checklist_refs = {r.id: db.checklist_number(r.id, r.process) for r in checklists.itertuples()}
    ui.recent_activity_feed(db.get_recent_activity(12), asset_tags, checklist_refs)
