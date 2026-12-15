"""
Dashboard page: the service desk at a glance. Every number, bar and row can be
clicked to drill down into the matching records.
"""

from datetime import timedelta

import altair as alt
import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import ui


def render():
    now = rules.now()
    agent = st.session_state["agent"]
    tickets = rules.add_sla_columns(db.get_tickets(), now)
    assets = db.get_assets()
    checklists = db.get_checklists()

    open_t = tickets[tickets["status"].isin(rules.OPEN_STATUSES)]
    breached = open_t[open_t["sla"] == "Breached"]
    at_risk = open_t[open_t["sla"] == "At risk"]
    mine = open_t[open_t["assigned_to"] == agent]
    unassigned = open_t[open_t["assigned_to"] == "Unassigned"]
    resolved = tickets[tickets["status"] == "Resolved"]
    sla_met = (resolved["sla"] == "Met").mean() * 100 if len(resolved) else 0
    active_lists = checklists[checklists["done_tasks"] < checklists["total_tasks"]]

    greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"
    st.title(f"{greeting}, {agent.split()[0]} 👋")
    st.caption(f"Service desk overview · Perth time {now:%A %d %B, %I:%M %p}")

    # --- KPI cards -------------------------------------------------------------
    cols = st.columns(6)
    ui.kpi_card(cols[0], "Open tickets", len(open_t), f"{len(unassigned)} unassigned",
                "kpi_open", ui.show_tickets)
    ui.kpi_card(cols[1], "Breached SLA", len(breached), "open and overdue",
                "kpi_breached", ui.show_tickets, {"f_view": "Breached"})
    ui.kpi_card(cols[2], "At risk", len(at_risk), "under 25% time left",
                "kpi_risk", ui.show_tickets, {"f_sla": ["At risk"]})
    ui.kpi_card(cols[3], "Assigned to me", len(mine), "your open queue",
                "kpi_mine", ui.show_tickets, {"f_view": "Assigned to me"})
    ui.kpi_card(cols[4], "SLA met", f"{sla_met:.0f}%", f"of {len(resolved)} resolved",
                "kpi_met", ui.show_tickets, {"f_view": "Resolved"})
    ui.kpi_card(cols[5], "On/offboarding", len(active_lists), "in progress",
                "kpi_lists", ui.navigate, {"page": "onboarding", "open_checklist": None})

    # --- Needs attention ------------------------------------------------------
    st.subheader("🚨 Needs attention")
    st.caption("Open tickets that are breached or at risk, most overdue first. Click a row to open the ticket.")
    urgent = pd.concat([breached, at_risk]).sort_values("hours_left")
    ui.clickable_table(
        pd.DataFrame({
            "Number": urgent["id"].map(db.ticket_number),
            "Priority": urgent["priority"].map(lambda p: f"{rules.PRIORITY_ICONS[p]} {p}"),
            "Title": urgent["title"],
            "Requester": urgent["requester"],
            "Status": urgent["status"],
            "Assigned to": urgent["assigned_to"],
            "SLA": urgent["sla"].map(lambda s: f"{rules.SLA_ICONS[s]} {s}"),
            "Time left": urgent["hours_left"].map(rules.format_hours),
        }),
        urgent["id"], ui.open_ticket, key="tbl_urgent", height=min(38 + 35 * len(urgent), 320),
    )

    st.divider()

    # --- Clickable charts -------------------------------------------------------
    st.caption("👆 Click any bar to open the matching tickets or assets.")
    c1, c2, c3 = st.columns(3, gap="large")
    with c1:
        st.subheader("Open by priority")
        ui.clickable_bar_chart(
            ui.count_rows(open_t["priority"], rules.PRIORITIES), "priority", key="chart_priority",
            category_title=None, count_title="Tickets", colour_map=rules.PRIORITY_COLOURS,
            on_click=lambda bar: ui.show_tickets(f_priority=[bar["priority"]]))
    with c2:
        st.subheader("Open by status")
        ui.clickable_bar_chart(
            ui.count_rows(open_t["status"], rules.OPEN_STATUSES), "status", key="chart_status",
            category_title=None, count_title="Tickets",
            colour_map={s: rules.STATUS_COLOURS[s] for s in rules.OPEN_STATUSES},
            on_click=lambda bar: ui.show_tickets(f_status=[bar["status"]]))
    with c3:
        st.subheader("Open by technician")
        ui.clickable_bar_chart(
            ui.count_rows(open_t["assigned_to"], rules.TECHNICIANS), "assigned_to", key="chart_tech",
            category_title=None, count_title="Tickets", horizontal=True,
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
        st.subheader("Tickets created vs resolved (last 7 days)")
        days = pd.date_range(end=pd.Timestamp(now).normalize(), periods=7, freq="D")
        created = tickets["created_at"].dt.normalize().value_counts()
        resolved_per_day = tickets["resolved_at"].dropna().dt.normalize().value_counts()
        trend = pd.DataFrame({
            "day": list(days) * 2,
            "count": [created.get(d, 0) for d in days] + [resolved_per_day.get(d, 0) for d in days],
            "type": ["Created"] * 7 + ["Resolved"] * 7,
        })
        st.altair_chart(
            alt.Chart(trend, height=240).mark_line(point=True, strokeWidth=3).encode(
                x=alt.X("day:T", title=None, axis=alt.Axis(format="%a %d")),
                y=alt.Y("count:Q", title="Tickets", axis=alt.Axis(tickMinStep=1)),
                color=alt.Color("type:N", title=None, legend=alt.Legend(orient="bottom"),
                                scale=alt.Scale(range=[rules.HEX["blue"], rules.HEX["green"]])),
                tooltip=[alt.Tooltip("day:T", format="%a %d %b"), "type", "count"],
            ),
            width="stretch",
        )

    st.divider()
    st.subheader("🕑 Recent activity")
    st.caption("Everything that happens is logged. Click a reference to open the record.")
    asset_tags = dict(zip(assets["id"], assets["asset_tag"]))
    checklist_refs = {r.id: db.checklist_number(r.id, r.process) for r in checklists.itertuples()}
    ui.recent_activity_feed(db.get_recent_activity(10), asset_tags, checklist_refs)
