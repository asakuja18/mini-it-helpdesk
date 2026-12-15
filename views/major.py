"""
Major Incidents workbench (incident response).

A major incident is an outage with big business impact (here: every P1 is proposed
automatically). The major incident manager accepts it, opens a bridge call, links
child incidents, sends stakeholder updates on a fixed rhythm, works through the
response playbook and, once service is restored, completes a post-incident review (PIR).
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui


@st.dialog("Accept major incident", width="large")
def accept_dialog(t):
    st.write(f"Declare **{db.ticket_number(t.id)} · {t.title}** a major incident?")
    impact = st.text_area("Business impact *", placeholder="Who is affected and what can't they do?")
    bridge = st.text_input("Bridge call", value="Teams bridge: 'MI – " + t.title[:30] + "'")
    st.caption(f"Stakeholders notified: {', '.join(rules.MAJOR_STAKEHOLDERS)}. "
               f"Updates are due every {rules.COMMS_INTERVAL_MINUTES} minutes.")
    if st.button("Accept and notify stakeholders", type="primary", width="stretch"):
        if not impact.strip():
            st.error("Describe the business impact first.")
            return
        db.accept_major(int(t.id), st.session_state["agent"], impact.strip(), bridge.strip())
        ui.flash("Major incident declared. Stakeholders notified.", "🚨")
        st.rerun()


@st.dialog("Reject proposal")
def reject_dialog(t):
    reason = st.text_input("Reason *", placeholder="e.g. Only one user affected, a normal P1 is enough")
    if st.button("Reject", type="primary", width="stretch") and reason.strip():
        db.reject_major(int(t.id), st.session_state["agent"], reason.strip())
        ui.flash("Proposal rejected")
        st.rerun()


@st.dialog("Link child incidents", width="large")
def children_dialog(t, tickets):
    candidates = tickets[tickets["status"].isin(rules.OPEN_STATUSES) & (tickets["id"] != t.id) &
                         tickets["parent_id"].isna() & (tickets["major_state"] == "")]
    same_ci = candidates[candidates["ci_id"] == t.ci_id]["id"].tolist() if pd.notna(t.ci_id) else []
    picked = st.multiselect("Incidents", candidates["id"].tolist(), default=same_ci,
                            format_func=lambda i: f"{db.ticket_number(i)} · {candidates.set_index('id').loc[i, 'title']} "
                                                  f"({candidates.set_index('id').loc[i, 'requester']})")
    st.caption("Incidents on the same configuration item are pre-selected.")
    if st.button("Link", type="primary", width="stretch"):
        for cid in picked:
            db.update_ticket(int(cid), st.session_state["agent"], parent_id=int(t.id), status="On Hold",
                             hold_reason="Awaiting problem")
        ui.flash(f"{len(picked)} incident(s) linked")
        st.rerun()


def send_update(ticket_id, key):
    text = st.session_state[key].strip()
    if text:
        db.send_major_update(ticket_id, st.session_state["agent"], text)
        st.session_state[key] = ""
        ui.flash("Update sent to stakeholders", "📣")


def toggle_task(task_id, key):
    db.set_major_task(task_id, st.session_state[key], st.session_state["agent"])


def save_pir(ticket_id, prefix):
    s = st.session_state
    parts = [s[f"{prefix}_{f}"].strip() for f in ("summary", "cause", "actions", "lessons")]
    if not all(parts):
        ui.flash("Fill in all four PIR sections.", "⚠️")
        return
    db.save_pir(ticket_id, s["agent"], *parts)
    ui.flash("Post-incident review completed", "📝")


def board(tickets):
    st.title("🚨 Major Incidents")
    st.caption("Incident response for outages with big business impact. Every P1 is proposed automatically.")
    majors = tickets[tickets["major_state"] != ""].sort_values("created_at", ascending=False)
    proposed = majors[majors["major_state"] == "Proposed"]
    active = majors[majors["major_state"] == "Accepted"]
    past = majors[majors["major_state"].isin(["Resolved", "PIR complete"])]

    c = st.columns(3)
    c[0].metric("Active", len(active))
    c[1].metric("Awaiting decision", len(proposed))
    c[2].metric("Past (with PIR)", f"{len(past)} ({(past['major_state'] == 'PIR complete').sum()})")

    for label, df in (("Awaiting decision", proposed), ("Active", active), ("Past", past)):
        st.subheader(label)
        if df.empty:
            st.caption("None.")
            continue
        for t in df.itertuples():
            with st.container(border=True):
                a, b = st.columns([5, 1], vertical_alignment="center")
                a.markdown(f"**{db.ticket_number(t.id)} · {t.title}**  \n"
                           f"{ui.state_badge(t.major_state)} {ui.priority_badge(t.priority)} {ui.status_badge(t.status)} "
                           f":gray[opened {ui.time_ago(t.created_at)} · {t.assignment_group} · {t.assigned_to}]")
                b.button("Open", key=f"mi_{t.id}", on_click=ui.open_major, args=(t.id,), width="stretch")


def workbench(tickets, ticket_id):
    match = tickets[tickets["id"] == ticket_id]
    if match.empty:
        st.session_state["open_major"] = None
        st.rerun()
    t = db.clean(match.iloc[0])
    tid = int(t.id)
    mi = db.get_major(tid)
    now = rules.now()

    ui.back_button("Back to major incidents", "open_major")
    st.title(f"🚨 {db.ticket_number(tid)} · {t.title}")
    st.markdown(f"{ui.state_badge(t.major_state)} {ui.priority_badge(t.priority)} {ui.status_badge(t.status)} "
                f":gray[opened {ui.time_ago(t.created_at)} · duration {rules.format_hours(((t.resolved_at if pd.notna(t.resolved_at) else now) - t.created_at).total_seconds() / 3600)}]")
    ui.stage_bar(["Proposed", "Accepted", "Resolved", "PIR complete"], t.major_state)

    b = st.columns(5)
    b[0].button("Open incident form", on_click=ui.open_ticket, args=(tid,), width="stretch")
    if t.major_state == "Proposed":
        if b[1].button("✅ Accept", type="primary", width="stretch"):
            accept_dialog(t)
        if b[2].button("✕ Reject", width="stretch"):
            reject_dialog(t)
        st.info("Waiting for the major incident manager to accept or reject. Accepting opens the playbook, "
                "notifies stakeholders and starts the update timer.")
        ui.timeline(db.get_activity("ticket", tid))
        return
    if t.major_state == "Accepted" and b[1].button("🔗 Link child incidents", width="stretch"):
        children_dialog(t, tickets)

    left, right = st.columns([3, 2], gap="large")
    with left:
        with st.container(border=True):
            ui.section_label("Situation")
            st.markdown(f"**Business impact:** {mi.business_impact}  \n**Bridge:** {mi.bridge}  \n"
                        f"**Major incident manager:** {mi.manager} · **Resolver:** {t.assignment_group} / {t.assigned_to}")
            if pd.notna(t.change_id):
                c = itsm.get_change(t.change_id)
                st.warning(f"Likely cause: recent change **{rules.number('change', c.id)} · {c.title}**")
                st.button("Open the change →", on_click=ui.open_change, args=(int(c.id),), type="tertiary")

        if t.major_state == "Accepted":
            with st.container(border=True):
                ui.section_label("Stakeholder updates")
                left_min = (mi.next_update_at - now).total_seconds() / 60
                if left_min < 0:
                    st.error(f"⏰ Next update is **{int(-left_min)} min overdue**")
                else:
                    st.markdown(f"⏱️ Next update due in **{int(left_min)} min** ({mi.next_update_at:%I:%M %p})")
                key = f"mi_update_{tid}"
                st.text_area("Update", key=key, height=80, label_visibility="collapsed",
                             placeholder="What's happening, what we're doing, when the next update is.")
                st.button("📣 Send update to stakeholders", on_click=send_update, args=(tid, key), type="primary")

        comms = db.get_activity("ticket", tid)
        with st.container(border=True):
            ui.section_label("Timeline")
            ui.timeline(comms[comms["kind"].isin(["comms", "note", "resolution", "major_state", "status", "assigned",
                                                  "task", "change_id", "created"])])

    with right:
        with st.container(border=True):
            ui.section_label("Response playbook")
            tasks = db.get_major_tasks(tid)
            st.progress(tasks["done"].mean() if len(tasks) else 0,
                        text=f"{int(tasks['done'].sum())} of {len(tasks)} steps done")
            for task in tasks.itertuples():
                key = f"mt_{task.id}_{task.done}"
                st.checkbox(task.step, value=bool(task.done), key=key, on_change=toggle_task, args=(task.id, key))

        with st.container(border=True):
            ui.section_label("Affected services (from the CMDB)")
            if pd.isna(t.ci_id):
                st.caption("No configuration item set on the incident.")
            else:
                ci = itsm.get_ci(t.ci_id)
                st.button(f"{rules.CI_ICONS[ci.ci_class]} {ci['name']} (cause)", key="mi_ci", type="tertiary",
                          on_click=ui.open_ci, args=(int(ci.id),))
                cis = itsm.get_cis().set_index("id")
                for up in sorted(itsm.impacted_by(t.ci_id)):
                    row = cis.loc[up]
                    st.button(f"↑ {rules.CI_ICONS[row.ci_class]} {row['name']}", key=f"mi_up_{up}", type="tertiary",
                              on_click=ui.open_ci, args=(int(up),))

        with st.container(border=True):
            kids = db.get_children(tid)
            ui.section_label(f"Child incidents ({len(kids)})")
            if kids.empty:
                st.caption("None linked yet.")
            for k in kids.itertuples():
                st.button(f"{db.ticket_number(k.id)} · {k.requester} ({k.status})", key=f"kid_{k.id}",
                          type="tertiary", on_click=ui.open_ticket, args=(k.id,))

    if t.major_state in ("Resolved", "PIR complete"):
        st.subheader("📝 Post-incident review")
        if t.major_state == "PIR complete":
            with st.container(border=True):
                st.markdown(f"**What happened:** {mi.pir_summary}\n\n**Root cause:** {mi.pir_root_cause}\n\n"
                            f"**Actions:**\n\n{mi.pir_actions}\n\n**Lessons learned:** {mi.pir_lessons}")
                st.caption(f"Completed {ui.short_time(mi.pir_done_at)}")
        else:
            prefix = f"pir_{tid}"
            st.text_area("What happened (timeline summary)", key=f"{prefix}_summary")
            st.text_area("Root cause", key=f"{prefix}_cause")
            st.text_area("Actions to stop it happening again (owner, date)", key=f"{prefix}_actions")
            st.text_area("Lessons learned (what went well / badly)", key=f"{prefix}_lessons")
            st.button("Complete PIR", type="primary", on_click=save_pir, args=(tid, prefix))


def render():
    tickets = db.tickets_with_sla()
    if st.session_state.get("open_major"):
        workbench(tickets, st.session_state["open_major"])
    else:
        board(tickets)
