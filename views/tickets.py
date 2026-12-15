"""
Incidents page: the incident queue, the incident form and its pop-ups
(new incident, put on hold, resolve, create problem, create knowledge article).

Modelled on ServiceNow's incident form: caller, category, configuration item,
assignment group + assigned to, impact × urgency = priority, response and
resolution SLAs, work notes (internal) vs additional comments (seen by the caller),
and links to problem, change, parent incident and knowledge.
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui

QUEUE_VIEWS = ["All open", "Assigned to me", "My groups", "Unassigned", "Breached", "Major", "Resolved", "Everything"]


def ci_options():
    cis = itsm.get_cis()
    return [None] + cis["id"].tolist(), dict(zip(cis["id"], cis["name"]))


# ---------------------------------------------------------------------------
# Pop-up forms
# ---------------------------------------------------------------------------
@st.dialog("New incident", width="large")
def new_ticket_dialog(requester=None):
    staff = db.get_staff()["name"].tolist()
    title = st.text_input("Short description *", placeholder="e.g. Outlook keeps asking for my password")
    suggestions = itsm.suggest_articles(title)
    if not suggestions.empty:
        st.info("💡 **Knowledge articles that may solve this:** " + " · ".join(
            f"{itsm.kb_number(a.id)} {a.title}" for a in suggestions.itertuples()))
    description = st.text_area("Description", placeholder="What's happening? Any error message?")
    c1, c2, c3 = st.columns(3)
    requester = c1.selectbox("Caller *", staff, index=staff.index(requester) if requester in staff else 0)
    channel = c2.selectbox("Channel", rules.CHANNELS, index=1)
    category = c3.selectbox("Category", rules.TICKET_CATEGORIES)
    ids, names = ci_options()
    ci_id = c1.selectbox("Configuration item", ids, format_func=lambda i: names.get(i, "— none —"))
    impact = c2.selectbox("Impact", rules.IMPACT_LEVELS, index=2,
                          help="High = whole company or a key system · Medium = a team · Low = one person")
    urgency = c3.selectbox("Urgency", rules.URGENCY_LEVELS, index=2,
                           help="High = work has stopped · Medium = work is slowed · Low = can wait")
    default_group = rules.CATEGORY_GROUP[category]
    group = c1.selectbox("Assignment group", rules.GROUP_NAMES, index=rules.GROUP_NAMES.index(default_group),
                         help="Filled in by the assignment rule for the category. You can override it.")
    assigned = c2.selectbox("Assigned to", ["Unassigned"] + db.group_members(group))

    priority = rules.get_priority(impact, urgency)
    st.markdown(f"Priority {ui.priority_badge(priority)} → target resolution **{rules.SLA_HOURS[priority]:g} hours**"
                + (" · :red[**will be proposed as a major incident**]" if priority == "P1" else ""))
    with st.expander("How is priority worked out?"):
        m1, m2 = st.columns(2)
        m1.dataframe(rules.priority_matrix_table(), hide_index=True)
        m2.dataframe(rules.sla_table(), hide_index=True)

    if st.button("Submit", type="primary", width="stretch"):
        if not title.strip():
            st.error("Please enter a short description.")
            return
        tid = db.add_ticket(title.strip(), description.strip(), requester, category, impact, urgency,
                            assigned_to=assigned, actor=st.session_state["agent"], channel=channel,
                            assignment_group=group, ci_id=ci_id)
        ui.flash(f"{db.ticket_number(tid)} created as {priority}")
        ui.open_ticket(tid)
        st.rerun()


@st.dialog("Resolve incident")
def resolve_dialog(ticket_id):
    st.write(f"Resolving **{db.ticket_number(ticket_id)}**. What fixed it?")
    code = st.selectbox("Resolution code *", rules.CLOSE_CODES)
    note = st.text_area("Resolution notes *", placeholder="e.g. Reset the user's password and confirmed login works.")
    st.caption("The caller is notified and can reopen it from the portal. It closes itself after 3 days.")
    if st.button("Resolve", type="primary", width="stretch"):
        if not note.strip():
            st.error("Resolution notes are required, so the next person knows what fixed it.")
            return
        agent = st.session_state["agent"]
        db.add_ticket_note(ticket_id, agent, note.strip(), kind="resolution")
        db.update_ticket(ticket_id, agent, status="Resolved", close_code=code)
        ui.flash(f"{db.ticket_number(ticket_id)} resolved")
        st.rerun()


@st.dialog("Put on hold")
def hold_dialog(ticket_id):
    reason = st.selectbox("On-hold reason *", rules.HOLD_REASONS)
    note = st.text_input("Note", placeholder="e.g. Waiting for Dell to send a new screen")
    st.caption("While on hold the incident stays open, so the SLA clock keeps running in this demo.")
    if st.button("Put on hold", type="primary", width="stretch"):
        agent = st.session_state["agent"]
        if note.strip():
            db.add_ticket_note(ticket_id, agent, note.strip())
        db.update_ticket(ticket_id, agent, status="On Hold", hold_reason=reason)
        ui.flash(f"{db.ticket_number(ticket_id)} on hold")
        st.rerun()


@st.dialog("Create problem from incident", width="large")
def problem_dialog(t):
    st.caption("Use a problem when incidents keep coming back, to find and fix the root cause.")
    title = st.text_input("Problem statement *", value=t.title)
    description = st.text_area("Description", value=t.description or "")
    c1, c2 = st.columns(2)
    priority = c1.selectbox("Priority", rules.PRIORITIES, index=rules.PRIORITIES.index(t.priority))
    group = c2.selectbox("Assignment group", rules.GROUP_NAMES, index=rules.GROUP_NAMES.index(t.assignment_group))
    similar = db.get_tickets()
    similar = similar[(similar["title"] == t.title) & (similar["id"] != t.id) & similar["problem_id"].isna()]
    link = st.multiselect("Also link these similar incidents", similar["id"].tolist(), default=similar["id"].tolist()[:5],
                          format_func=lambda i: f"{db.ticket_number(i)} · {similar.set_index('id').loc[i, 'requester']}")
    if st.button("Create problem", type="primary", width="stretch"):
        pid = itsm.add_problem(title, description, priority, group, st.session_state["agent"],
                               ci_id=None if pd.isna(t.ci_id) else int(t.ci_id), incident_ids=[int(t.id)] + link)
        ui.flash(f"{rules.number('problem', pid)} created and {len(link) + 1} incident(s) linked")
        ui.open_problem(pid)
        st.rerun()


@st.dialog("Create knowledge article", width="large")
def kb_dialog(t, resolution):
    st.caption("Turn this fix into an article so the next person (or the caller) can solve it themselves.")
    title = st.text_input("Title *", value=f"How to fix: {t.title}")
    category = st.selectbox("Category", rules.KB_CATEGORIES, index=1)
    body = st.text_area("Article", height=200,
                        value=f"**Symptoms**\n\n{t.description or t.title}\n\n**Fix**\n\n{resolution}")
    if st.button("Save as draft and submit for review", type="primary", width="stretch"):
        agent = st.session_state["agent"]
        kb_id = itsm.add_article(title, category, body, agent, ci_id=None if pd.isna(t.ci_id) else int(t.ci_id))
        itsm.update_article(kb_id, agent, state="Review")
        db.run_action("UPDATE tickets SET kb_id = ? WHERE id = ?", (kb_id, int(t.id)))
        db.log_activity("ticket", int(t.id), agent, "note", f"Knowledge article {itsm.kb_number(kb_id)} created from this incident")
        ui.flash(f"{itsm.kb_number(kb_id)} submitted for review")
        st.rerun()


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------
def assign_to_me(ticket_id):
    agent = st.session_state["agent"]
    db.update_ticket(ticket_id, agent, assigned_to=agent)
    ui.flash(f"{db.ticket_number(ticket_id)} assigned to you")


def set_status(ticket_id, status):
    db.update_ticket(ticket_id, st.session_state["agent"], status=status)
    ui.flash(f"{db.ticket_number(ticket_id)} → {status}")


def propose_major(ticket_id):
    db.propose_major(ticket_id, st.session_state["agent"])
    ui.flash("Proposed as a major incident. The major incident manager has been notified.", "🚨")


def save_note(ticket_id, key, kind_key):
    text = st.session_state[key].strip()
    if text:
        kind = "comment" if st.session_state[kind_key] == "Comment to caller" else "note"
        db.add_ticket_note(ticket_id, st.session_state["agent"], text, kind=kind)
        st.session_state[key] = ""
        ui.flash("Comment sent to the caller" if kind == "comment" else "Work note added", "💬")


def save_fields(ticket_id, version):
    s = st.session_state
    value = lambda f: s[f"edit_{f}_{ticket_id}_{version}"]  # noqa: E731
    changed = db.update_ticket(ticket_id, s["agent"], category=value("category"), ci_id=value("ci"),
                               assignment_group=value("group"), assigned_to=value("assigned"),
                               impact=value("impact"), urgency=value("urgency"), problem_id=value("problem"),
                               change_id=value("change"), parent_id=value("parent"))
    ui.flash("Incident updated" if changed else "Nothing changed", "✅" if changed else "ℹ️")


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------
def queue(tickets):
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("🎫 Incidents")
    if button.button("➕ New incident", type="primary", width="stretch"):
        new_ticket_dialog()

    for key, value in ui.TICKET_FILTER_DEFAULTS.items():
        st.session_state.setdefault(key, value)

    view = st.segmented_control("Queue", QUEUE_VIEWS, key="f_view", label_visibility="collapsed") or "All open"
    search = st.text_input("Search", key="f_search", placeholder="🔍 Search by number, description or caller…",
                           label_visibility="collapsed")
    filter_keys = ["f_priority", "f_status", "f_sla", "f_group", "f_tech", "f_category"]
    filtered = any(set(st.session_state[k]) != set(ui.TICKET_FILTER_DEFAULTS[k]) for k in filter_keys)
    with st.expander("Filters" + (" (active)" if filtered else ""), expanded=filtered):
        f1, f2, f3 = st.columns(3)
        priorities = f1.multiselect("Priority", rules.PRIORITIES, key="f_priority")
        statuses = f2.multiselect("State", rules.TICKET_STATUSES, key="f_status")
        slas = f3.multiselect("SLA", ui.TICKET_FILTER_DEFAULTS["f_sla"], key="f_sla")
        f4, f5, f6 = st.columns(3)
        groups = f4.multiselect("Assignment group", rules.GROUP_NAMES, key="f_group")
        techs = f5.multiselect("Assigned to", rules.TECHNICIANS, key="f_tech")
        categories = f6.multiselect("Category", rules.TICKET_CATEGORIES, key="f_category")

    if filtered:
        labels = {"f_priority": "Priority", "f_status": "State", "f_sla": "SLA", "f_group": "Group",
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
        "My groups": is_open & tickets["assignment_group"].isin(db.groups_of(agent)),
        "Unassigned": is_open & (tickets["assigned_to"] == "Unassigned"),
        "Breached": is_open & (tickets["sla"] == "Breached"),
        "Major": tickets["major_state"] != "",
        "Resolved": tickets["status"].isin(rules.DONE_STATUSES),
        "Everything": tickets["id"] > 0,
    }
    shown = tickets[
        view_rules[view] & tickets["priority"].isin(priorities) & tickets["status"].isin(statuses)
        & tickets["sla"].isin(slas) & tickets["assigned_to"].isin(techs) & tickets["category"].isin(categories)
        & tickets["assignment_group"].isin(groups)
    ]
    if search:
        text = shown["id"].map(db.ticket_number) + " " + shown["title"] + " " + shown["requester"]
        shown = shown[text.str.contains(search, case=False, regex=False)]
    shown = (shown.sort_values("resolved_at", ascending=False) if view == "Resolved"
             else shown.sort_values(["priority", "hours_left"]))

    st.caption(f"**{len(shown)}** incidents · click a row to open it")
    ui.clickable_table(
        pd.DataFrame({
            "Number": shown["id"].map(db.ticket_number),
            "Priority": shown["priority"].map(ui.priority_text),
            "Short description": shown["title"] + shown["major_state"].map(lambda m: "  🚨" if m else ""),
            "Caller": shown["requester"],
            "State": shown["status"],
            "Assignment group": shown["assignment_group"],
            "Assigned to": shown["assigned_to"],
            "SLA": shown["sla"].map(lambda s: f"{rules.SLA_ICONS[s]} {s}"),
            "Time left": shown["hours_left"].map(rules.format_hours),
            "SLA used": shown["sla_used_pct"].clip(upper=100),
        }),
        shown["id"], ui.open_ticket, key="tbl_tickets", height=ui.table_height(len(shown)),
        column_config={
            "SLA used": st.column_config.ProgressColumn("SLA used", min_value=0, max_value=100, format="%d%%",
                                                        width="small"),
            "Short description": st.column_config.TextColumn(width="medium"),
            "Number": st.column_config.TextColumn(width="small"),
            "Priority": st.column_config.TextColumn(width="small"),
        },
    )


# ---------------------------------------------------------------------------
# Incident form
# ---------------------------------------------------------------------------
def detail(tickets, ticket_id):
    match = tickets[tickets["id"] == ticket_id]
    if match.empty:
        st.session_state["open_ticket"] = None
        st.rerun()
    t = db.clean(match.iloc[0])
    agent = st.session_state["agent"]
    tid = int(t.id)
    is_open = t.status in rules.OPEN_STATUSES

    ui.back_button("Back to incidents", "open_ticket")
    if t.major_state in ("Proposed", "Accepted"):
        st.markdown(f'<div class="mi-banner">🚨 <b>Major incident ({t.major_state})</b>. '
                    f'Coordination, stakeholder updates and the PIR happen in the Major Incidents workbench.</div>',
                    unsafe_allow_html=True)
        st.button("Open the major incident workbench →", on_click=ui.open_major, args=(tid,), type="tertiary")
    if pd.notna(t.parent_id):
        st.info(f"This is a child of **{db.ticket_number(t.parent_id)}**. It is resolved automatically with its parent.")
        st.button(f"Open parent {db.ticket_number(t.parent_id)} →", on_click=ui.open_ticket, args=(int(t.parent_id),),
                  type="tertiary")

    st.title(f"{db.ticket_number(tid)} · {t.title}")
    st.markdown(f"{ui.priority_badge(t.priority)} {ui.status_badge(t.status)} {ui.sla_badge(t.sla)} "
                f"{ui.badge(t.category, 'gray')} {ui.badge(t.channel, 'gray')}"
                + (f" {ui.badge('On hold: ' + t.hold_reason, 'orange')}" if t.status == "On Hold" and t.hold_reason else "")
                + f"  :gray[Opened {ui.time_ago(t.created_at)} by {t.requester}]")
    ui.stage_bar(["New", "In Progress", "Resolved", "Closed"], "In Progress" if t.status == "On Hold" else t.status)

    buttons = []
    members = db.group_members(t.assignment_group)
    if is_open:
        if t.assigned_to != agent and agent in members:
            buttons.append(("🙋 Assign to me", assign_to_me, (tid,)))
        if t.status != "In Progress":
            buttons.append(("▶️ Start work", set_status, (tid, "In Progress")))
        if not t.major_state:
            buttons.append(("🚨 Propose major", propose_major, (tid,)))
    elif t.status == "Resolved":
        buttons.append(("↩️ Reopen", set_status, (tid, "In Progress")))
    cols = st.columns(7)
    for col, (label, action, args) in zip(cols, buttons):
        col.button(label, on_click=action, args=args, width="stretch")
    n = len(buttons)
    if is_open:
        if t.status != "On Hold" and cols[n].button("⏸️ On hold", width="stretch"):
            hold_dialog(tid)
        if cols[n + 1].button("✅ Resolve", type="primary", width="stretch"):
            resolve_dialog(tid)
    if pd.isna(t.problem_id) and cols[min(n + 2, 6)].button("🔍 Problem", width="stretch"):
        problem_dialog(t)
    activity = db.get_activity("ticket", tid)
    resolution = activity[activity["kind"] == "resolution"]["message"]
    if not is_open and pd.isna(t.kb_id) and len(resolution) and cols[min(n + 1, 6)].button("📘 KB article", width="stretch"):
        kb_dialog(t, resolution.iloc[0])

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            ui.section_label("Description")
            st.write(t.description or "_No description given._")

        with st.container(border=True):
            ui.section_label("Incident fields")
            version = int(t.updated_at.timestamp())
            k = lambda f: f"edit_{f}_{tid}_{version}"  # noqa: E731
            ids, names = ci_options()
            f1, f2 = st.columns(2)
            f1.selectbox("Category", rules.TICKET_CATEGORIES, index=rules.TICKET_CATEGORIES.index(t.category),
                         key=k("category"))
            ci_now = None if pd.isna(t.ci_id) else int(t.ci_id)
            f2.selectbox("Configuration item", ids, index=ids.index(ci_now), key=k("ci"),
                         format_func=lambda i: names.get(i, "— none —"))
            group = f1.selectbox("Assignment group", rules.GROUP_NAMES, key=k("group"),
                                 index=rules.GROUP_NAMES.index(t.assignment_group))
            people = ["Unassigned"] + db.group_members(group)
            f2.selectbox("Assigned to", people, key=k("assigned"),
                         index=people.index(t.assigned_to) if t.assigned_to in people else 0,
                         help="Only members of the assignment group are listed.")
            f1.selectbox("Impact", rules.IMPACT_LEVELS, index=rules.IMPACT_LEVELS.index(t.impact), key=k("impact"))
            f2.selectbox("Urgency", rules.URGENCY_LEVELS, index=rules.URGENCY_LEVELS.index(t.urgency), key=k("urgency"))

            with st.expander("Related records (problem, change, parent incident)"):
                problems = itsm.get_problems()
                p_ids = [None] + problems["id"].tolist()
                p_now = None if pd.isna(t.problem_id) else int(t.problem_id)
                st.selectbox("Problem", p_ids, index=p_ids.index(p_now), key=k("problem"),
                             format_func=lambda i: "— none —" if i is None else
                             f"{rules.number('problem', i)} · {problems.set_index('id').loc[i, 'title']}")
                changes = itsm.get_changes()
                c_ids = [None] + changes["id"].tolist()
                c_now = None if pd.isna(t.change_id) else int(t.change_id)
                st.selectbox("Caused by change", c_ids, index=c_ids.index(c_now), key=k("change"),
                             format_func=lambda i: "— none —" if i is None else
                             f"{rules.number('change', i)} · {changes.set_index('id').loc[i, 'title']}")
                parents = tickets[tickets["status"].isin(rules.OPEN_STATUSES) & (tickets["id"] != tid)]
                par_ids = [None] + parents["id"].tolist()
                par_now = None if pd.isna(t.parent_id) else int(t.parent_id)
                if par_now not in par_ids:
                    par_ids.append(par_now)
                st.selectbox("Parent incident", par_ids, index=par_ids.index(par_now), key=k("parent"),
                             format_func=lambda i: "— none —" if i is None else
                             f"{db.ticket_number(i)} · {tickets.set_index('id').loc[i, 'title']}")
            st.caption("Priority is recalculated from impact × urgency when you save. "
                       "Changing the group clears the assignee if they're not in the new group.")
            st.button("Save", on_click=save_fields, args=(tid, version), type="primary")

        with st.container(border=True):
            ui.section_label("Activity")
            note_key, kind_key = f"note_{tid}", f"notekind_{tid}"
            st.segmented_control("Type", ["Work note (internal)", "Comment to caller"], key=kind_key,
                                 default="Work note (internal)", label_visibility="collapsed")
            st.text_area("Add", key=note_key, placeholder="Work notes are only seen by IT. Comments are emailed to the caller.",
                         label_visibility="collapsed", height=80)
            st.button("💬 Post", on_click=save_note, args=(tid, note_key, kind_key))
            st.divider()
            ui.timeline(activity)

    with side:
        with st.container(border=True):
            ui.section_label("SLAs")
            resp = {"Met": "✅", "Breached": "🔴", "Pending": "⏳"}[t.response_sla]
            st.markdown(f"**Response** {resp} {t.response_sla} · due {t.response_due:%I:%M %p}"
                        + (f"  \n:gray[First response {ui.short_time(t.first_response_at)}]"
                           if pd.notna(t.first_response_at) else ""))
            st.markdown(f"**Resolution** {rules.SLA_ICONS[t.sla]} {t.sla} · target {rules.SLA_HOURS[t.priority]:g} h  \n"
                        f":gray[Due {t.due_at:%a %d %b, %I:%M %p}]")
            if is_open:
                st.markdown(f"Time left: **{rules.format_hours(t.hours_left)}**")
            elif pd.notna(t.resolved_at):
                st.markdown(f"Resolved **{ui.short_time(t.resolved_at)}**" + (f" · {t.close_code}" if t.close_code else ""))
            st.progress(max(0, min(int(t.sla_used_pct), 100)) / 100, text=f"{int(t.sla_used_pct)}% of time used")
            if t.reassign_count:
                st.caption(f"Reassigned {int(t.reassign_count)} time(s)")
            if pd.notna(t.csat):
                st.markdown(f"Caller rated: **{'⭐' * int(t.csat)}**")

        with st.container(border=True):
            ui.section_label("Caller")
            person = db.get_person(t.requester)
            ui.person_link(t.requester, key="req_link")
            if person is not None:
                st.markdown(f"{person.job_title} · {person.department}  \n:gray[{person.email}]")

        with st.container(border=True):
            ui.section_label("Related records")
            any_link = False
            if pd.notna(t.ci_id):
                ci = itsm.get_ci(t.ci_id)
                affected = len(itsm.impacted_by(t.ci_id))
                st.button(f"{rules.CI_ICONS[ci.ci_class]} {ci['name']}", key="rel_ci", type="tertiary",
                          on_click=ui.open_ci, args=(int(t.ci_id),))
                st.caption(f"{ci.ci_class} · {affected} other CI(s) depend on it")
                any_link = True
            if pd.notna(t.problem_id):
                p = itsm.get_problem(t.problem_id)
                st.button(f"🔍 {rules.number('problem', p.id)} · {p.title}", key="rel_prb", type="tertiary",
                          on_click=ui.open_problem, args=(int(p.id),))
                if p.known_error and p.workaround:
                    st.success(f"**Known error workaround:** {p.workaround}")
                any_link = True
            if pd.notna(t.change_id):
                c = itsm.get_change(t.change_id)
                st.button(f"🔁 Caused by {rules.number('change', c.id)} · {c.title}", key="rel_chg", type="tertiary",
                          on_click=ui.open_change, args=(int(c.id),))
                any_link = True
            for child in db.get_children(tid).itertuples():
                st.button(f"↳ Child {db.ticket_number(child.id)} · {child.requester} ({child.status})", key=f"child_{child.id}",
                          type="tertiary", on_click=ui.open_ticket, args=(child.id,))
                any_link = True
            if pd.notna(t.kb_id):
                st.button(f"📘 {itsm.kb_number(t.kb_id)} (created from this)", key="rel_kb", type="tertiary",
                          on_click=ui.open_kb, args=(int(t.kb_id),))
                any_link = True
            if not any_link:
                st.caption("No linked records.")

        with st.container(border=True):
            ui.section_label("Suggested knowledge")
            sugg = itsm.suggest_articles(t.title + " " + (t.description or ""))
            if sugg.empty:
                st.caption("No matching articles.")
            for a in sugg.itertuples():
                st.button(f"📘 {itsm.kb_number(a.id)} · {a.title}", key=f"sugg_{a.id}", type="tertiary",
                          on_click=ui.open_kb, args=(a.id,))

        with st.container(border=True):
            ui.section_label("Caller's devices")
            devices = db.get_assets_held_by(t.requester)
            if devices.empty:
                st.caption("No devices assigned.")
            for d in devices.itertuples():
                st.button(f"{rules.ASSET_TYPE_ICONS[d.asset_type]} {d.asset_tag} · {d.model}",
                          key=f"dev_{d.id}", type="tertiary", on_click=ui.open_asset, args=(d.id,))

        with st.container(border=True):
            ui.section_label("Other incidents from this caller")
            others = tickets[(tickets["requester"] == t.requester) & (tickets["id"] != t.id)]
            if others.empty:
                st.caption("None.")
            for o in others.sort_values("created_at", ascending=False).head(5).itertuples():
                st.button(f"{db.ticket_number(o.id)} · {o.title} ({o.status})", key=f"other_{o.id}",
                          type="tertiary", on_click=ui.open_ticket, args=(o.id,))


def render():
    tickets = db.tickets_with_sla()
    if st.session_state.get("open_ticket"):
        detail(tickets, st.session_state["open_ticket"])
    else:
        queue(tickets)
