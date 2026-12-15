"""
People page: the staff directory and each person's profile, with their devices,
tickets and on/offboarding checklists all in one place.
"""

import pandas as pd
import streamlit as st

import database as db
import itsm
import helpdesk_rules as rules
import ui
from views.onboarding import leaver_dialog, new_starter_dialog
from views.tickets import new_ticket_dialog


def directory():
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("👥 People")
    if button.button("➕ New starter", type="primary", width="stretch"):
        new_starter_dialog()

    staff = db.get_staff(include_leavers=True)
    assets = db.get_assets()
    tickets = db.get_tickets()
    devices = assets[assets["status"] == "In use"].groupby("assigned_to").size()
    open_tickets = tickets[tickets["status"].isin(rules.OPEN_STATUSES)].groupby("requester").size()

    f1, f2, f3 = st.columns([3, 2, 1], vertical_alignment="bottom")
    search = f1.text_input("Search", placeholder="🔍 Name, job title or email…", label_visibility="collapsed")
    depts = f2.multiselect("Department", rules.DEPARTMENTS, placeholder="All departments",
                           label_visibility="collapsed")
    show_left = f3.toggle("Show leavers")

    shown = staff if show_left else staff[staff["active"] == 1]
    if depts:
        shown = shown[shown["department"].isin(depts)]
    if search:
        text = shown["name"] + " " + shown["job_title"].fillna("") + " " + shown["email"].fillna("")
        shown = shown[text.str.contains(search, case=False, regex=False)]

    st.caption(f"**{len(shown)}** people · click a row to open their profile")
    ui.clickable_table(
        pd.DataFrame({
            "Name": shown["name"],
            "Department": shown["department"],
            "Job title": shown["job_title"],
            "Email": shown["email"],
            "Devices": shown["name"].map(devices).fillna(0).astype(int),
            "Open incidents": shown["name"].map(open_tickets).fillna(0).astype(int),
            "Status": shown["active"].map({1: "🟢 Active", 0: "⚪ Left"}),
        }),
        shown["name"], ui.open_person, key="tbl_people", height=min(38 + 35 * len(shown), 660),
    )


def profile(name):
    person = db.get_person(name)
    if person is None:
        st.session_state["open_person"] = None
        st.rerun()

    ui.back_button("Back to people", "open_person")
    st.title(f"👤 {person['name']}")
    status = ui.badge("Active", "green") if person["active"] else ui.badge("Left the company", "gray")
    st.markdown(f"{status} {ui.badge(person['department'], 'gray')} "
                f":gray[{person['job_title']} · {person['email']} · manager: {person['manager'] or '—'} · "
                f"{person['location']}]")

    b = st.columns([1, 1, 3])
    if person["active"]:
        if b[0].button("🎫 Log an incident", type="primary", width="stretch"):
            new_ticket_dialog(requester=name)
        if b[1].button("👋 Start offboarding", width="stretch"):
            leaver_dialog(person=name)

    tickets = db.tickets_with_sla()
    theirs = tickets[tickets["requester"] == name].sort_values("created_at", ascending=False)
    devices = db.get_assets_held_by(name)
    checklists = db.get_checklists()
    lists = checklists[checklists["person_name"] == name]

    ritms = itsm.get_ritms()
    ritms = ritms[ritms["requested_for"] == name].sort_values("created_at", ascending=False)
    tab_dev, tab_tix, tab_req, tab_lists, tab_hist = st.tabs([
        f"💻 Devices ({len(devices)})", f"🎫 Incidents ({len(theirs)})", f"📦 Requests ({len(ritms)})",
        f"🧑‍💼 On/offboarding ({len(lists)})", "🕑 History"])
    with tab_req:
        ui.clickable_table(pd.DataFrame({
            "Number": ritms["id"].map(lambda i: rules.number("ritm", i)), "Item": ritms["item_name"],
            "Stage": ritms["state"], "Opened": ritms["created_at"].map(ui.time_ago)}),
            ritms["id"], ui.open_ritm, key="tbl_person_ritms")

    with tab_dev:
        ui.clickable_table(
            pd.DataFrame({
                "Tag": devices["asset_tag"],
                "Type": devices["asset_type"].map(lambda t: f"{rules.ASSET_TYPE_ICONS[t]} {t}"),
                "Model": devices["model"],
                "Serial": devices["serial_number"],
                "Purchased": devices["purchase_date"].dt.strftime("%b %Y"),
            }),
            devices["id"], ui.open_asset, key="tbl_person_devices",
        )
    with tab_tix:
        ui.clickable_table(
            pd.DataFrame({
                "Number": theirs["id"].map(db.ticket_number),
                "Priority": theirs["priority"].map(lambda p: f"{rules.PRIORITY_ICONS[p]} {p}"),
                "Short description": theirs["title"],
                "State": theirs["status"],
                "SLA": theirs["sla"].map(lambda s: f"{rules.SLA_ICONS[s]} {s}"),
                "Opened": theirs["created_at"].map(ui.time_ago),
            }),
            theirs["id"], ui.open_ticket, key="tbl_person_tickets",
        )
    with tab_lists:
        ui.clickable_table(
            pd.DataFrame({
                "Ref": [db.checklist_number(r.id, r.process) for r in lists.itertuples()],
                "Type": lists["process"],
                "Date": lists["key_date"].dt.strftime("%d %b %Y"),
                "Progress": lists["done_tasks"].astype(str) + " / " + lists["total_tasks"].astype(str),
            }),
            lists["id"], ui.open_checklist, key="tbl_person_lists",
        )
    with tab_hist:
        ui.timeline(db.get_activity("staff", name))


def render():
    if st.session_state.get("open_person"):
        profile(st.session_state["open_person"])
    else:
        directory()
