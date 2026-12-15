"""
Tickets page: the ticket queue, the ticket detail screen and the pop-up forms
for new tickets and resolving tickets.
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import ui

QUEUE_VIEWS = ["All open", "Assigned to me", "Unassigned", "Breached", "Resolved", "Everything"]


# ---------------------------------------------------------------------------
# Pop-up forms (st.dialog = a modal window on top of the page)
# ---------------------------------------------------------------------------
@st.dialog("New ticket", width="large")
def new_ticket_dialog(requester=None):
    staff = db.get_staff()["name"].tolist()
    title = st.text_input("Short summary *", placeholder="e.g. Outlook keeps asking for my password")
    description = st.text_area("Description", placeholder="What's happening? Any error message?")
    c1, c2 = st.columns(2)
    requester = c1.selectbox("Requester *", staff, index=staff.index(requester) if requester in staff else 0)
    category = c2.selectbox("Category", rules.TICKET_CATEGORIES)
    impact = c1.selectbox("Impact", rules.IMPACT_LEVELS, index=2,
                          help="High = whole company or a key system · Medium = a team · Low = one person")
    urgency = c2.selectbox("Urgency", rules.URGENCY_LEVELS, index=2,
                           help="High = work has stopped · Medium = work is slowed · Low = can wait")
    assigned = c1.selectbox("Assign to", rules.TECHNICIANS)

    priority = rules.get_priority(impact, urgency)
    st.markdown(f"Priority {ui.priority_badge(priority)} → target resolution "
                f"**{rules.SLA_HOURS[priority]} hours**")
    with st.expander("How is priority worked out?"):
        m1, m2 = st.columns(2)
        m1.dataframe(rules.priority_matrix_table(), hide_index=True)
        m2.dataframe(rules.sla_table(), hide_index=True)

    if st.button("Create ticket", type="primary", width="stretch"):
        if not title.strip():
            st.error("Please enter a short summary.")
            return
        ticket_id = db.add_ticket(title.strip(), description.strip(), requester, category,
                                  impact, urgency, assigned_to=assigned, actor=st.session_state["agent"])
        ui.flash(f"{db.ticket_number(ticket_id)} created as {priority}")
        ui.open_ticket(ticket_id)
        st.rerun()


@st.dialog("Resolve ticket")
def resolve_dialog(ticket_id):
    st.write(f"Resolving **{db.ticket_number(ticket_id)}**. What fixed it?")
    note = st.text_area("Resolution note *", placeholder="e.g. Reset the user's password and confirmed login works.")
    if st.button("Resolve ticket", type="primary", width="stretch"):
        if not note.strip():
            st.error("A resolution note is required, so the next person knows what fixed it.")
            return
        agent = st.session_state["agent"]
        db.add_ticket_note(ticket_id, agent, note.strip(), kind="resolution")
        db.update_ticket(ticket_id, agent, status="Resolved")
        ui.flash(f"{db.ticket_number(ticket_id)} resolved")
        st.rerun()


# ---------------------------------------------------------------------------
# Quick actions (used as button callbacks)
# ---------------------------------------------------------------------------
def assign_to_me(ticket_id):
    agent = st.session_state["agent"]
    db.update_ticket(ticket_id, agent, assigned_to=agent)
    ui.flash(f"{db.ticket_number(ticket_id)} assigned to you")


def set_status(ticket_id, status):
    db.update_ticket(ticket_id, st.session_state["agent"], status=status)
    ui.flash(f"{db.ticket_number(ticket_id)} → {status}")


def save_note(ticket_id, key):
    text = st.session_state[key].strip()
    if text:
        db.add_ticket_note(ticket_id, st.session_state["agent"], text)
        st.session_state[key] = ""  # clear the box (allowed inside a callback)
        ui.flash("Work note added", "💬")


def save_fields(ticket_id, version):
    s = st.session_state
    value = lambda field: s[f"edit_{field}_{ticket_id}_{version}"]
    changed = db.update_ticket(ticket_id, s["agent"], status=value("status"),
                               assigned_to=value("assigned"), impact=value("impact"),
                               urgency=value("urgency"))
    ui.flash("Ticket updated" if changed else "Nothing changed", "✅" if changed else "ℹ️")


# ---------------------------------------------------------------------------
# Ticket queue
# ---------------------------------------------------------------------------
def queue(tickets):
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("🎫 Tickets")
    if button.button("➕ New ticket", type="primary", width="stretch"):
        new_ticket_dialog()

    # Filters have keys (f_view, f_priority...) so the dashboard can set them.
    # setdefault = "use this value only if nothing is set yet".
    for key, value in ui.TICKET_FILTER_DEFAULTS.items():
        st.session_state.setdefault(key, value)

    view = st.segmented_control("Queue", QUEUE_VIEWS, key="f_view", label_visibility="collapsed") or "All open"
    search = st.text_input("Search", key="f_search", placeholder="🔍 Search by number, title or requester…",
                           label_visibility="collapsed")
    filter_keys = ["f_priority", "f_status", "f_sla", "f_tech", "f_category"]
    filtered = any(set(st.session_state[k]) != set(ui.TICKET_FILTER_DEFAULTS[k]) for k in filter_keys)
    with st.expander("Filters" + (" (active)" if filtered else ""), expanded=filtered):
        f1, f2, f3 = st.columns(3)
        priorities = f1.multiselect("Priority", rules.PRIORITIES, key="f_priority")
        statuses = f2.multiselect("Status", rules.TICKET_STATUSES, key="f_status")
        slas = f3.multiselect("SLA", ui.TICKET_FILTER_DEFAULTS["f_sla"], key="f_sla")
        f4, f5 = st.columns(2)
        techs = f4.multiselect("Assigned to", rules.TECHNICIANS, key="f_tech")
        categories = f5.multiselect("Category", rules.TICKET_CATEGORIES, key="f_category")

    if filtered:
        labels = {"f_priority": "Priority", "f_status": "Status", "f_sla": "SLA",
                  "f_tech": "Assigned to", "f_category": "Category"}
        parts = [f"**{labels[k]}:** {', '.join(st.session_state[k]) or 'none'}" for k in filter_keys
                 if set(st.session_state[k]) != set(ui.TICKET_FILTER_DEFAULTS[k])]
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.markdown("🔎 Filtered by " + " · ".join(parts))
        c2.button("✕ Clear filters", on_click=ui.show_tickets, kwargs={"f_view": view}, width="stretch")

    agent = st.session_state["agent"]
    is_open = tickets["status"].isin(rules.OPEN_STATUSES)
    view_rules = {
        "All open": is_open,
        "Assigned to me": is_open & (tickets["assigned_to"] == agent),
        "Unassigned": is_open & (tickets["assigned_to"] == "Unassigned"),
        "Breached": is_open & (tickets["sla"] == "Breached"),
        "Resolved": tickets["status"] == "Resolved",
        "Everything": tickets["status"].notna(),
    }
    shown = tickets[
        view_rules[view]
        & tickets["priority"].isin(priorities) & tickets["status"].isin(statuses)
        & tickets["sla"].isin(slas) & tickets["assigned_to"].isin(techs)
        & tickets["category"].isin(categories)
    ]
    if search:
        text = shown["id"].map(db.ticket_number) + " " + shown["title"] + " " + shown["requester"]
        shown = shown[text.str.contains(search, case=False, regex=False)]

    if view == "Resolved":
        shown = shown.sort_values("resolved_at", ascending=False)
    else:
        shown = shown.sort_values(["priority", "hours_left"])

    st.caption(f"**{len(shown)}** tickets · click a row to open it")
    ui.clickable_table(
        pd.DataFrame({
            "Number": shown["id"].map(db.ticket_number),
            "Priority": shown["priority"].map(lambda p: f"{rules.PRIORITY_ICONS[p]} {p}"),
            "Title": shown["title"],
            "Requester": shown["requester"],
            "Status": shown["status"],
            "Assigned to": shown["assigned_to"],
            "SLA": shown["sla"].map(lambda s: f"{rules.SLA_ICONS[s]} {s}"),
            "Time left": shown["hours_left"].map(rules.format_hours),
            "SLA used": shown["sla_used_pct"].clip(upper=100),
        }),
        shown["id"], ui.open_ticket, key="tbl_tickets",
        height=min(38 + 35 * len(shown), 620),
        column_config={
            "SLA used": st.column_config.ProgressColumn("SLA used", min_value=0, max_value=100, format="%d%%",
                                                        width="small"),
            "Title": st.column_config.TextColumn(width="medium"),
            "Number": st.column_config.TextColumn(width="small"),
            "Priority": st.column_config.TextColumn(width="small"),
        },
    )


# ---------------------------------------------------------------------------
# Ticket detail screen
# ---------------------------------------------------------------------------
def detail(tickets, ticket_id):
    match = tickets[tickets["id"] == ticket_id]
    if match.empty:
        st.session_state["open_ticket"] = None
        st.rerun()
    t = match.iloc[0]
    agent = st.session_state["agent"]
    is_open = t.status != "Resolved"

    ui.back_button("Back to tickets", "open_ticket")
    st.title(f"{db.ticket_number(t.id)} · {t.title}")
    st.markdown(f"{ui.priority_badge(t.priority)} {ui.status_badge(t.status)} {ui.sla_badge(t.sla)} "
                f"{ui.badge(t.category, 'gray')}  :gray[Opened {ui.time_ago(t.created_at)} by {t.requester}]")

    # Quick action buttons - only the ones that make sense right now
    tid = int(t.id)
    buttons = []
    if is_open:
        if t.assigned_to != agent:
            buttons.append(("🙋 Assign to me", assign_to_me, (tid,)))
        if t.status != "In Progress":
            buttons.append(("▶️ Start work", set_status, (tid, "In Progress")))
        if t.status != "Waiting":
            buttons.append(("⏸️ Set to waiting", set_status, (tid, "Waiting")))
    else:
        buttons.append(("↩️ Reopen", set_status, (tid, "In Progress")))
    cols = st.columns(6)
    for col, (label, action, args) in zip(cols, buttons):
        col.button(label, on_click=action, args=args, width="stretch")
    if is_open and cols[len(buttons)].button("✅ Resolve", type="primary", width="stretch"):
        resolve_dialog(tid)

    main, side = st.columns([2, 1], gap="large")

    with main:
        with st.container(border=True):
            ui.section_label("Description")
            st.write(t.description or "_No description given._")

        with st.container(border=True):
            ui.section_label("Ticket fields")
            # Widgets inside a form only send their values when 'Save' is clicked.
            # 'version' changes whenever the ticket is updated, so the form always
            # starts from the latest saved values.
            version = int(t.updated_at.timestamp())
            with st.form(f"fields_{t.id}", border=False):
                f1, f2 = st.columns(2)
                f1.selectbox("Status", rules.TICKET_STATUSES, index=rules.TICKET_STATUSES.index(t.status),
                             key=f"edit_status_{t.id}_{version}")
                f2.selectbox("Assigned to", rules.TECHNICIANS, key=f"edit_assigned_{t.id}_{version}",
                             index=rules.TECHNICIANS.index(t.assigned_to))
                f1.selectbox("Impact", rules.IMPACT_LEVELS, index=rules.IMPACT_LEVELS.index(t.impact),
                             key=f"edit_impact_{t.id}_{version}")
                f2.selectbox("Urgency", rules.URGENCY_LEVELS, index=rules.URGENCY_LEVELS.index(t.urgency),
                             key=f"edit_urgency_{t.id}_{version}")
                st.caption("Priority is recalculated from impact × urgency when you save.")
                st.form_submit_button("Save changes", on_click=save_fields, args=(int(t.id), version))

        with st.container(border=True):
            ui.section_label("Work notes & history")
            note_key = f"note_{t.id}"
            st.text_area("Add a work note", key=note_key, placeholder="What did you do or find out?",
                         label_visibility="collapsed", height=80)
            st.button("💬 Add note", on_click=save_note, args=(int(t.id), note_key))
            st.divider()
            ui.timeline(db.get_activity("ticket", t.id))

    with side:
        with st.container(border=True):
            ui.section_label("SLA")
            st.markdown(f"Target **{rules.SLA_HOURS[t.priority]} h** for {t.priority}")
            st.markdown(f"Due **{t.due_at:%a %d %b, %I:%M %p}**")
            if is_open:
                st.markdown(f"Time left: **{rules.format_hours(t.hours_left)}**")
            else:
                st.markdown(f"Resolved **{t.resolved_at:%a %d %b, %I:%M %p}**")
            st.progress(min(int(t.sla_used_pct), 100) / 100, text=f"{int(t.sla_used_pct)}% of time used")

        with st.container(border=True):
            ui.section_label("Requester")
            person = db.get_person(t.requester)
            ui.person_link(t.requester, key="req_link")
            if person is not None:
                st.markdown(f"{person.job_title} · {person.department}  \n:gray[{person.email}]")

        with st.container(border=True):
            ui.section_label("Requester's devices")
            devices = db.get_assets_held_by(t.requester)
            if devices.empty:
                st.caption("No devices assigned.")
            for d in devices.itertuples():
                st.button(f"{rules.ASSET_TYPE_ICONS[d.asset_type]} {d.asset_tag} · {d.model}",
                          key=f"dev_{d.id}", type="tertiary", on_click=ui.open_asset, args=(d.id,))

        with st.container(border=True):
            ui.section_label("Other tickets from this person")
            others = tickets[(tickets["requester"] == t.requester) & (tickets["id"] != t.id)]
            if others.empty:
                st.caption("None.")
            for o in others.sort_values("created_at", ascending=False).head(5).itertuples():
                st.button(f"{db.ticket_number(o.id)} · {o.title} ({o.status})", key=f"other_{o.id}",
                          type="tertiary", on_click=ui.open_ticket, args=(o.id,))


def render():
    tickets = rules.add_sla_columns(db.get_tickets(), rules.now())
    if st.session_state.get("open_ticket"):
        detail(tickets, st.session_state["open_ticket"])
    else:
        queue(tickets)
