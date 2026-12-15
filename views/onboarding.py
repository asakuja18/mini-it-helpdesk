"""
On/offboarding page: checklists for new starters and leavers, the checklist
detail screen with tick boxes, and the 'New starter' / 'Leaver' pop-up forms.
"""

from datetime import timedelta

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import ui


# ---------------------------------------------------------------------------
# Pop-up forms
# ---------------------------------------------------------------------------
@st.dialog("New starter", width="large")
def new_starter_dialog():
    agent = st.session_state["agent"]
    c1, c2 = st.columns(2)
    name = c1.text_input("Full name *")
    department = c2.selectbox("Department", rules.DEPARTMENTS)
    job_title = c1.text_input("Job title")
    start = c2.date_input("Start date", value=rules.now().date() + timedelta(days=7), format="DD/MM/YYYY")

    assets = db.get_assets()
    spare = assets[(assets["status"] == "In stock") & (assets["asset_type"] == "Laptop")]
    options = ["— decide later —"] + [f"{r.asset_tag} · {r.model}" for r in spare.itertuples()]
    laptop = st.selectbox("Laptop from stock", options,
                          help="Pick a spare laptop now and it is assigned straight away.")

    if st.button("Create starter & checklist", type="primary", width="stretch"):
        name = name.strip()
        if not name:
            st.error("Please enter a name.")
            return
        if db.staff_exists(name):
            st.error(f"{name} is already in the staff directory.")
            return
        db.add_staff(name, department, job_title.strip(), actor=agent)
        checklist_id = db.create_checklist(name, "Onboarding", department, start, actor=agent)
        if not laptop.startswith("—"):
            tag = laptop.split(" · ")[0]
            asset_id = int(spare.loc[spare["asset_tag"] == tag, "id"].iloc[0])
            db.update_asset(asset_id, name, "In use", agent, note="Issued as part of onboarding")
            tasks = db.get_tasks(checklist_id)
            laptop_task = tasks[tasks["task"].str.contains("laptop", case=False)]
            if not laptop_task.empty:
                db.set_task_done(int(laptop_task["id"].iloc[0]), True, actor=agent)
        ui.flash(f"Onboarding checklist created for {name}")
        ui.open_checklist(checklist_id)
        st.rerun()


@st.dialog("Leaver", width="large")
def leaver_dialog(person=None):
    agent = st.session_state["agent"]
    staff = db.get_staff()
    names = staff["name"].tolist()
    leaver = st.selectbox("Who is leaving? *", names, index=names.index(person) if person in names else 0)
    last_day = st.date_input("Last day", value=rules.now().date() + timedelta(days=14), format="DD/MM/YYYY")

    held = db.get_assets_held_by(leaver)
    if held.empty:
        st.caption(f"{leaver} has no assets to collect.")
    else:
        st.markdown(f"**{len(held)}** item(s) to collect - a task is added for each:")
        st.dataframe(held[["asset_tag", "asset_type", "model"]], hide_index=True, width="stretch")

    if st.button("Start offboarding", type="primary", width="stretch"):
        existing = db.get_checklists()
        already = existing[(existing["person_name"] == leaver) & (existing["process"] == "Offboarding")
                           & (existing["done_tasks"] < existing["total_tasks"])]
        if not already.empty:
            st.error(f"{leaver} already has an offboarding checklist in progress.")
            return
        department = staff.loc[staff["name"] == leaver, "department"].iloc[0]
        checklist_id = db.create_checklist(leaver, "Offboarding", department, last_day, actor=agent)
        ui.flash(f"Offboarding started for {leaver}")
        ui.open_checklist(checklist_id)
        st.rerun()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def tick(task_id, key):
    db.set_task_done(task_id, st.session_state[key], actor=st.session_state["agent"])


def due_text(row):
    if row.done_tasks == row.total_tasks:
        return "✅ Complete"
    days = (row.key_date.date() - rules.now().date()).days
    word = "Starts" if row.process == "Onboarding" else "Leaves"
    if days > 1:
        return f"{word} in {days} days"
    if days == 1:
        return f"{word} tomorrow"
    if days == 0:
        return f"⚡ {word} today"
    ago = "yesterday" if days == -1 else f"{abs(days)} days ago"
    return f"⚠️ Last day was {ago}" if row.process == "Offboarding" else f"Started {ago}"


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------
def checklist_list(checklists):
    head, b1, b2 = st.columns([3, 1, 1], vertical_alignment="bottom")
    head.title("🧑‍💼 On/offboarding")
    if b1.button("➕ New starter", type="primary", width="stretch"):
        new_starter_dialog()
    if b2.button("👋 Leaver", width="stretch"):
        leaver_dialog()

    view = st.segmented_control("Show", ["In progress", "Completed", "All"], default="In progress",
                                key="ob_view", label_visibility="collapsed") or "In progress"
    complete = checklists["done_tasks"] == checklists["total_tasks"]
    shown = {"In progress": checklists[~complete], "Completed": checklists[complete], "All": checklists}[view]

    st.caption(f"**{len(shown)}** checklists · click a row to open it")
    ui.clickable_table(
        pd.DataFrame({
            "Ref": [db.checklist_number(r.id, r.process) for r in shown.itertuples()],
            "Type": shown["process"].map({"Onboarding": "🟢 Onboarding", "Offboarding": "🔴 Offboarding"}),
            "Person": shown["person_name"],
            "Department": shown["department"],
            "Date": shown["key_date"].dt.date,
            "When": [due_text(r) for r in shown.itertuples()],
            "Progress": (shown["done_tasks"] / shown["total_tasks"] * 100).round(0),
            "Tasks": shown["done_tasks"].astype(str) + " / " + shown["total_tasks"].astype(str),
        }),
        shown["id"], ui.open_checklist, key="tbl_checklists",
        column_config={
            "Progress": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d%%"),
            "Date": st.column_config.DateColumn(format="ddd DD MMM YYYY"),
        },
    )


# ---------------------------------------------------------------------------
# Detail
# ---------------------------------------------------------------------------
def detail(checklist_id):
    c = db.get_checklist(checklist_id)
    tasks = db.get_tasks(checklist_id)
    ref = db.checklist_number(c.id, c.process)
    done = int(c.done_tasks) == int(c.total_tasks)

    ui.back_button("Back to checklists", "open_checklist")
    icon = "🟢" if c.process == "Onboarding" else "🔴"
    st.title(f"{icon} {ref} · {c.process}: {c.person_name}")
    st.markdown(f"{ui.badge(c.department, 'gray')} "
                f"{ui.badge('Complete', 'green') if done else ui.badge('In progress', 'blue')} "
                f":gray[{due_text(c)} · {c.key_date:%A %d %B %Y}]")

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            st.progress(int(c.done_tasks) / int(c.total_tasks),
                        text=f"{int(c.done_tasks)} of {int(c.total_tasks)} tasks done")
            if done:
                st.success(f"All done! {'Welcome aboard' if c.process == 'Onboarding' else 'Offboarding complete'} 🎉")
            for area, area_tasks in tasks.groupby("area", sort=False):
                ui.section_label(area)
                for task in area_tasks.itertuples():
                    key = f"task_{task.id}"
                    st.checkbox(task.task, value=bool(task.done), key=key, on_change=tick, args=(task.id, key))
            if c.process == "Offboarding":
                st.caption("Ticking a 'Collect …' task returns that asset to stock in the register. "
                           "Finishing every task marks the person as left.")

        with st.container(border=True):
            ui.section_label("History")
            ui.timeline(db.get_activity("checklist", c.id))

    with side:
        with st.container(border=True):
            ui.section_label("Person")
            ui.person_link(c.person_name, key="cl_person")
            person = db.get_person(c.person_name)
            if person is not None:
                st.markdown(f"{person.job_title} · {person.department}  \n:gray[{person.email}]")
                if not person.active:
                    st.markdown(ui.badge("Has left the company", "gray"))
        with st.container(border=True):
            ui.section_label("Devices currently held")
            held = db.get_assets_held_by(c.person_name)
            if held.empty:
                st.caption("None.")
            for d in held.itertuples():
                st.button(f"{rules.ASSET_TYPE_ICONS[d.asset_type]} {d.asset_tag} · {d.model}", key=f"cl_dev_{d.id}",
                          type="tertiary", on_click=ui.open_asset, args=(d.id,))


def render():
    if st.session_state.get("open_checklist"):
        detail(st.session_state["open_checklist"])
    else:
        checklist_list(db.get_checklists())
