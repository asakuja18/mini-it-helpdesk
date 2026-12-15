"""
app.py
------
The screens of the app (the user interface), built with Streamlit.

How Streamlit works in one sentence: every time the user clicks or types something,
Streamlit runs this whole file again from top to bottom and redraws the page.
That is why data lives in the database (or st.session_state), not in normal variables.

Run locally with:   streamlit run app.py
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
from sample_data import load_sample_data

st.set_page_config(page_title="Mini IT Helpdesk", page_icon="🛠️", layout="wide")

SLA_LABELS = {
    "Breached": "🔴 Breached",
    "At risk": "🟠 At risk",
    "On track": "🟢 On track",
    "Met": "✅ Met",
}
NOBODY = "— nobody —"


# ---------------------------------------------------------------------------
# Start-up: create tables and load fake data if the database is empty.
# @st.cache_resource means "run this only once per server start",
# not on every click.
# ---------------------------------------------------------------------------
@st.cache_resource
def setup_database():
    db.create_tables()
    if db.is_empty():
        load_sample_data()
    return True


setup_database()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def flash(message, kind="success"):
    """Save a message to show after the page reloads (st.rerun clears the screen)."""
    st.session_state["flash"] = (message, kind)


def show_flash():
    if "flash" in st.session_state:
        message, kind = st.session_state.pop("flash")
        getattr(st, kind)(message)  # st.success(...) or st.error(...)


def load_tickets():
    """Tickets from the database plus the calculated SLA columns."""
    return rules.add_sla_columns(db.get_tickets(), rules.now())


def tickets_for_display(df):
    """Pick and rename columns so the table is easy to read."""
    return pd.DataFrame({
        "ID": df["id"],
        "Priority": df["priority"],
        "SLA": df["sla"].map(SLA_LABELS),
        "Hours left": df["hours_left"],
        "Title": df["title"],
        "Requester": df["requester"],
        "Category": df["category"],
        "Status": df["status"],
        "Assigned to": df["assigned_to"],
        "Created": df["created_at"].dt.strftime("%d %b %H:%M"),
        "Due": df["due_at"].dt.strftime("%d %b %H:%M"),
    })


# ---------------------------------------------------------------------------
# Page 1: Dashboard
# ---------------------------------------------------------------------------
def page_dashboard():
    st.title("📊 Dashboard")
    st.caption(f"Perth time: {rules.now():%A %d %B %Y, %I:%M %p}")

    tickets = load_tickets()
    assets = db.get_assets()
    checklists = db.get_checklists()

    open_tickets = tickets[tickets["status"].isin(rules.OPEN_STATUSES)]
    breached_open = open_tickets[open_tickets["sla"] == "Breached"]
    resolved = tickets[tickets["status"] == "Resolved"]
    sla_met_pct = (resolved["sla"] == "Met").mean() * 100 if len(resolved) else 0
    active_checklists = checklists[checklists["done_tasks"] < checklists["total_tasks"]]

    # Row of headline numbers (KPIs)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Open tickets", len(open_tickets))
    c2.metric("Open & breached SLA", len(breached_open))
    c3.metric("Open P1 tickets", int((open_tickets["priority"] == "P1").sum()))
    c4.metric("SLA met (resolved)", f"{sla_met_pct:.0f}%")
    c5.metric("Active on/offboarding", len(active_checklists))

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("Open tickets by priority")
        by_priority = open_tickets["priority"].value_counts().reindex(rules.PRIORITIES, fill_value=0)
        st.bar_chart(by_priority, x_label="Priority", y_label="Tickets")

        st.subheader("Open tickets by status")
        by_status = open_tickets["status"].value_counts().reindex(rules.OPEN_STATUSES, fill_value=0)
        st.bar_chart(by_status, x_label="Status", y_label="Tickets")
    with right:
        st.subheader("Open tickets by technician")
        st.bar_chart(open_tickets["assigned_to"].value_counts(), x_label="Technician",
                     y_label="Tickets", horizontal=True)

        st.subheader("Assets by status")
        by_asset_status = pd.crosstab(assets["status"], assets["asset_type"])
        st.bar_chart(by_asset_status, x_label="Status", y_label="Assets", horizontal=True)

    st.subheader("🔴 Open tickets that have breached their target")
    if breached_open.empty:
        st.success("No open tickets have breached their target. 🎉")
    else:
        st.dataframe(tickets_for_display(breached_open.sort_values("hours_left")), hide_index=True)


# ---------------------------------------------------------------------------
# Page 2: Tickets
# ---------------------------------------------------------------------------
def create_ticket():
    """
    Runs when 'Create ticket' is clicked (a Streamlit 'callback').
    Callbacks run BEFORE the page redraws, so we can also clear the form here.
    """
    s = st.session_state
    if not s.new_title.strip():
        flash("Please enter a short summary for the ticket.", "error")
        return
    ticket_id = db.add_ticket(s.new_title.strip(), s.new_description.strip(), s.new_requester,
                              s.new_category, s.new_impact, s.new_urgency, s.new_assigned)
    priority = rules.get_priority(s.new_impact, s.new_urgency)
    flash(f"Ticket #{ticket_id} created as {priority} "
          f"(target {rules.SLA_HOURS[priority]} hours).")
    s.new_title = ""
    s.new_description = ""


def page_tickets():
    st.title("🎫 Tickets")
    show_flash()
    tickets = load_tickets()
    tab_list, tab_new, tab_update = st.tabs(["All tickets", "➕ New ticket", "✏️ Update a ticket"])

    # --- List with filters ---
    with tab_list:
        c1, c2, c3 = st.columns([2, 2, 1])
        status_filter = c1.multiselect("Status", rules.TICKET_STATUSES, default=rules.OPEN_STATUSES)
        priority_filter = c2.multiselect("Priority", rules.PRIORITIES, default=rules.PRIORITIES)
        breached_only = c3.checkbox("Breached only")

        view = tickets[tickets["status"].isin(status_filter) & tickets["priority"].isin(priority_filter)]
        if breached_only:
            view = view[view["sla"] == "Breached"]
        view = view.sort_values(["priority", "created_at"])

        st.caption(f"{len(view)} tickets. Hours left below zero = overdue.")
        st.dataframe(tickets_for_display(view), hide_index=True)

    # --- Create ---
    with tab_new:
        staff_names = db.get_staff()["name"].tolist()
        st.text_input("Short summary", key="new_title", placeholder="e.g. Outlook not opening")
        st.text_area("Description", key="new_description")
        c1, c2 = st.columns(2)
        c1.selectbox("Requester", staff_names, key="new_requester")
        c2.selectbox("Category", rules.TICKET_CATEGORIES, key="new_category")
        impact = c1.selectbox("Impact", rules.IMPACT_LEVELS, index=2, key="new_impact",
                              help="High = whole company or a key system. Medium = a team. Low = one person.")
        urgency = c2.selectbox("Urgency", rules.URGENCY_LEVELS, index=2, key="new_urgency",
                               help="High = work has stopped. Medium = work is slowed. Low = can wait.")
        c1.selectbox("Assign to", rules.TECHNICIANS, key="new_assigned")

        priority = rules.get_priority(impact, urgency)
        st.info(f"This ticket will be **{priority}**, "
                f"target resolution **{rules.SLA_HOURS[priority]} hours**.")
        st.button("Create ticket", type="primary", on_click=create_ticket)

        with st.expander("How is priority worked out?"):
            m1, m2 = st.columns(2)
            m1.write("**Priority matrix**")
            m1.dataframe(rules.priority_matrix_table(), hide_index=True)
            m2.write("**Target resolution times**")
            m2.dataframe(rules.sla_table(), hide_index=True)

    # --- Update ---
    with tab_update:
        ordered = tickets.sort_values("id", ascending=False)
        labels = {row.id: f"#{row.id}  [{row.priority}]  {row.title}  —  {row.status}"
                  for row in ordered.itertuples()}
        ticket_id = st.selectbox("Choose a ticket", list(labels), format_func=lambda i: labels[i])
        t = tickets[tickets["id"] == ticket_id].iloc[0]

        st.markdown(
            f"**Requester:** {t.requester}  ·  **Category:** {t.category}  ·  "
            f"**Impact/Urgency:** {t.impact} / {t.urgency}  \n"
            f"**Created:** {t.created_at:%d %b %H:%M}  ·  **Due:** {t.due_at:%d %b %H:%M}  ·  "
            f"**SLA:** {SLA_LABELS[t.sla]}"
        )
        if t.description:
            st.caption(t.description)

        c1, c2 = st.columns(2)
        # The key includes the ticket id, so the boxes reset when you pick another ticket.
        new_status = c1.selectbox("Status", rules.TICKET_STATUSES,
                                  index=rules.TICKET_STATUSES.index(t.status), key=f"status_{ticket_id}")
        tech_index = rules.TECHNICIANS.index(t.assigned_to) if t.assigned_to in rules.TECHNICIANS else 0
        new_assigned = c2.selectbox("Assigned to", rules.TECHNICIANS, index=tech_index,
                                    key=f"assigned_{ticket_id}")

        if st.button("Save changes", type="primary"):
            db.update_ticket(int(ticket_id), new_status, new_assigned)
            flash(f"Ticket #{ticket_id} updated: {new_status}, assigned to {new_assigned}.")
            st.rerun()


# ---------------------------------------------------------------------------
# Page 3: Assets
# ---------------------------------------------------------------------------
def page_assets():
    st.title("💻 Asset register")
    show_flash()
    assets = db.get_assets()
    staff_names = db.get_staff()["name"].tolist()
    tab_list, tab_new, tab_update = st.tabs(["Asset register", "➕ Add asset", "✏️ Update asset"])

    with tab_list:
        c1, c2, c3 = st.columns(3)
        type_filter = c1.multiselect("Type", rules.ASSET_TYPES, default=rules.ASSET_TYPES)
        status_filter = c2.multiselect("Status", rules.ASSET_STATUSES, default=rules.ASSET_STATUSES)
        search = c3.text_input("Search person or model")

        view = assets[assets["asset_type"].isin(type_filter) & assets["status"].isin(status_filter)]
        if search:
            text = view["assigned_to"].fillna("") + " " + view["model"]
            view = view[text.str.contains(search, case=False)]

        age_years = (pd.Timestamp(rules.now()) - view["purchase_date"]).dt.days / 365
        st.caption(f"{len(view)} assets")
        st.dataframe(pd.DataFrame({
            "Tag": view["asset_tag"],
            "Type": view["asset_type"],
            "Model": view["model"],
            "Assigned to": view["assigned_to"].fillna("—"),
            "Status": view["status"],
            "Purchased": view["purchase_date"].dt.strftime("%d %b %Y"),
            "Age (years)": age_years.round(1),
        }), hide_index=True)

    with tab_new:
        c1, c2 = st.columns(2)
        asset_type = c1.selectbox("Type", rules.ASSET_TYPES)
        model = c2.text_input("Model / product", placeholder="e.g. Dell Latitude 5440")
        status = c1.selectbox("Status", rules.ASSET_STATUSES, index=1)
        holder = c2.selectbox("Assigned to", [NOBODY] + staff_names)
        purchased = c1.date_input("Purchase date", value=rules.now().date(), format="DD/MM/YYYY")
        st.caption(f"Asset tag will be **{db.next_asset_tag(asset_type)}**")

        if st.button("Add asset", type="primary"):
            holder = None if holder == NOBODY else holder
            error = rules.check_asset(status, holder) or (None if model.strip() else "Please enter a model.")
            if error:
                st.error(error)
            else:
                tag = db.add_asset(asset_type, model.strip(), holder, status, purchased)
                flash(f"Asset {tag} added.")
                st.rerun()

    with tab_update:
        labels = {row.id: f"{row.asset_tag}  {row.model}  —  {row.assigned_to or row.status}"
                  for row in assets.itertuples()}
        asset_id = st.selectbox("Choose an asset", list(labels), format_func=lambda i: labels[i])
        a = assets[assets["id"] == asset_id].iloc[0]

        holder_options = [NOBODY] + staff_names
        c1, c2 = st.columns(2)
        new_status = c1.selectbox("Status", rules.ASSET_STATUSES,
                                  index=rules.ASSET_STATUSES.index(a.status), key=f"astatus_{asset_id}")
        current_holder = a.assigned_to if a.assigned_to in staff_names else NOBODY
        new_holder = c2.selectbox("Assigned to", holder_options,
                                  index=holder_options.index(current_holder), key=f"aholder_{asset_id}")
        st.caption("Tip: to return an asset, set status to 'In stock' and assigned to '— nobody —'.")

        if st.button("Save asset", type="primary"):
            new_holder = None if new_holder == NOBODY else new_holder
            error = rules.check_asset(new_status, new_holder)
            if error:
                st.error(error)
            else:
                db.update_asset(int(asset_id), new_holder, new_status)
                flash(f"{a.asset_tag} updated.")
                st.rerun()


# ---------------------------------------------------------------------------
# Page 4: Onboarding and offboarding
# ---------------------------------------------------------------------------
def tick_task(task_id):
    """Callback: save the tick box straight to the database."""
    db.set_task_done(task_id, st.session_state[f"task_{task_id}"])


def page_checklists():
    st.title("🧑‍💼 Onboarding & offboarding")
    show_flash()
    tab_list, tab_starter, tab_leaver = st.tabs(["Checklists", "➕ New starter", "👋 Leaver"])

    with tab_list:
        checklists = db.get_checklists()
        hide_done = st.checkbox("Hide completed checklists", value=True)
        if hide_done:
            checklists = checklists[checklists["done_tasks"] < checklists["total_tasks"]]
        if checklists.empty:
            st.info("No checklists to show.")

        for c in checklists.itertuples():
            icon = "🟢" if c.process == "Onboarding" else "🔴"
            day_word = "starts" if c.process == "Onboarding" else "last day"
            key_date = pd.to_datetime(c.key_date)
            title = (f"{icon} {c.process}: {c.person_name} ({c.department}) · {day_word} "
                     f"{key_date:%d %b %Y} · {c.done_tasks}/{c.total_tasks} done")
            with st.expander(title):
                st.progress(c.done_tasks / c.total_tasks if c.total_tasks else 0)
                tasks = db.get_tasks(c.id)
                for area, area_tasks in tasks.groupby("area", sort=False):
                    st.markdown(f"**{area}**")
                    for task in area_tasks.itertuples():
                        st.checkbox(task.task, value=bool(task.done), key=f"task_{task.id}",
                                    on_change=tick_task, args=(task.id,))
                if c.process == "Offboarding":
                    st.caption("Ticking a 'Collect ...' task puts that asset back 'In stock' in the register.")

    with tab_starter:
        name = st.text_input("Full name")
        c1, c2 = st.columns(2)
        department = c1.selectbox("Department", rules.DEPARTMENTS)
        job_title = c2.text_input("Job title")
        start_date = c1.date_input("Start date", value=rules.now().date(), format="DD/MM/YYYY")

        if st.button("Create onboarding checklist", type="primary"):
            if not name.strip():
                st.error("Please enter a name.")
            elif db.staff_exists(name.strip()):
                st.error(f"{name.strip()} is already in the staff list.")
            else:
                db.add_staff(name.strip(), department, job_title.strip())
                db.create_checklist(name.strip(), "Onboarding", department, start_date)
                flash(f"Onboarding checklist created for {name.strip()}.")
                st.rerun()

    with tab_leaver:
        staff = db.get_staff()
        leaver = st.selectbox("Who is leaving?", staff["name"].tolist())
        last_day = st.date_input("Last day", value=rules.now().date(), format="DD/MM/YYYY")

        held = db.get_assets_held_by(leaver)
        if held.empty:
            st.caption(f"{leaver} has no assets assigned.")
        else:
            st.write(f"{leaver} holds **{len(held)}** asset(s). A return task will be added for each:")
            st.dataframe(held[["asset_tag", "asset_type", "model"]], hide_index=True)

        if st.button("Create offboarding checklist", type="primary"):
            department = staff.loc[staff["name"] == leaver, "department"].iloc[0]
            db.create_checklist(leaver, "Offboarding", department, last_day)
            flash(f"Offboarding checklist created for {leaver}.")
            st.rerun()


# ---------------------------------------------------------------------------
# Sidebar menu and page routing
# ---------------------------------------------------------------------------
PAGES = {
    "📊 Dashboard": page_dashboard,
    "🎫 Tickets": page_tickets,
    "💻 Assets": page_assets,
    "🧑‍💼 On/offboarding": page_checklists,
}

st.sidebar.title("🛠️ Mini IT Helpdesk")
choice = st.sidebar.radio("Go to", list(PAGES))
st.sidebar.divider()
st.sidebar.caption(
    "Demo app with **fake data**. Feel free to create and edit things. "
    "Changes are shared with other visitors and are wiped when the app restarts."
)
if st.sidebar.button("🔄 Reset demo data"):
    load_sample_data()
    st.session_state.clear()
    st.rerun()

PAGES[choice]()  # draw the chosen page
