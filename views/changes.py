"""
Change management: plan, risk-assess, approve and schedule changes to IT services.

  Standard  - pre-approved, low-risk, from a template (no CAB)
  Normal    - New → Assess → Authorize (CAB approval) → Scheduled → Implement → Review → Closed
  Emergency - skips Assess; only the Emergency CAB approves

Includes a risk questionnaire, conflict detection (same CI at the same time, change
freezes), the change calendar and a link to incidents the change caused.
"""

from datetime import datetime, time, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui

NEXT_LABEL = {"Assess": "Submit for assessment", "Authorize": "Request CAB approval", "Scheduled": "Schedule",
              "Implement": "Start implementing", "Review": "Implementation done → Review", "Closed": "Close change"}


@st.dialog("New change", width="large")
def new_change_dialog(problem=None, template=None):
    agent = st.session_state["agent"]
    cis = itsm.get_cis()
    ci_names = dict(zip(cis["id"], cis["name"]))
    ctype = "Standard" if template else st.segmented_control("Type", rules.CHANGE_TYPES, default="Normal",
                                                             key="nc_type") or "Normal"
    if template:
        st.markdown(f"Standard change template: **{template['name']}** · pre-approved, no CAB needed")
    title = st.text_input("Short description *", value=template["name"] if template else
                          (f"Fix for {rules.number('problem', problem.id)}: {problem.title}" if problem is not None else ""))
    description = st.text_area("Description and justification", height=70,
                               value=problem.fix_notes or "" if problem is not None else "")
    c1, c2 = st.columns(2)
    default_group = template["group"] if template else (problem.assignment_group if problem is not None else rules.GROUP_NAMES[0])
    group = c1.selectbox("Assignment group", rules.GROUP_NAMES, index=rules.GROUP_NAMES.index(default_group))
    ci_default = itsm.ci_id_by_name(template["ci"]) if template else (
        None if problem is None or pd.isna(problem.ci_id) else int(problem.ci_id))
    ci_ids = [None] + cis["id"].tolist()
    ci_id = c2.selectbox("Configuration item", ci_ids, index=ci_ids.index(ci_default),
                         format_func=lambda i: ci_names.get(i, "— none —"))
    day = c1.date_input("Planned date", value=(rules.now() + timedelta(days=3)).date())
    start_t = c2.time_input("Start time", value=time(19, 0))
    hours = c1.number_input("Duration (hours)", 0.5, 24.0, float(template["hours"]) if template else 2.0, 0.5)
    start = datetime.combine(day, start_t)
    end = start + timedelta(hours=hours)

    score = 0
    if ctype != "Standard":
        st.markdown("**Risk assessment**")
        for i, (question, points) in enumerate(rules.RISK_QUESTIONS):
            if st.checkbox(question, key=f"risk_{i}"):
                score += points
        risk = rules.risk_from_score(score)
        st.markdown(f"Calculated risk: {ui.state_badge(risk)} (score {score})"
                    + (" · approvers: " + ", ".join(rules.ECAB_MEMBERS if ctype == "Emergency" else rules.CAB_MEMBERS)))

    plan = st.text_area("Implementation plan", value=template["plan"] if template else "", height=70)
    backout = st.text_area("Back-out plan", value=template["backout"] if template else "", height=70)
    test = st.text_area("Test plan", value=template["test"] if template else "", height=70)

    temp = pd.Series({"id": -1, "ci_id": ci_id, "planned_start": pd.Timestamp(start), "planned_end": pd.Timestamp(end)})
    for issue in itsm.change_conflicts(temp):
        st.warning(f"⚠️ Conflict: {issue}")

    if st.button("Create change", type="primary", width="stretch"):
        if not title.strip():
            st.error("Enter a short description.")
            return
        if ctype != "Standard" and not backout.strip():
            st.error("A back-out plan is required for Normal and Emergency changes.")
            return
        cid = itsm.add_change(title.strip(), description.strip(), ctype, group, agent, start, end, agent, ci_id=ci_id,
                              risk_score=score, justification=description.strip(), implementation_plan=plan,
                              backout_plan=backout, test_plan=test,
                              problem_id=None if problem is None else int(problem.id))
        ui.flash(f"{rules.number('change', cid)} created")
        ui.open_change(cid)
        st.rerun()


@st.dialog("Close change")
def close_dialog(change_id):
    code = st.selectbox("Close code *", rules.CHANGE_CLOSE_CODES)
    notes = st.text_area("Close notes *", placeholder="What happened? Any issues?")
    if st.button("Close change", type="primary", width="stretch"):
        if not notes.strip():
            st.error("Add close notes.")
            return
        itsm.move_change(change_id, st.session_state["agent"], close_code=code, close_notes=notes.strip())
        ui.flash(f"{rules.number('change', change_id)} closed: {code}")
        st.rerun()


@st.dialog("Cancel change")
def cancel_dialog(change_id):
    reason = st.text_input("Reason *")
    if st.button("Cancel change", type="primary", width="stretch") and reason.strip():
        itsm.cancel_change(change_id, st.session_state["agent"], reason.strip())
        ui.flash("Change canceled")
        st.rerun()


def advance(change_id):
    target = itsm.move_change(change_id, st.session_state["agent"])
    ui.flash(f"{rules.number('change', change_id)} → {target}" +
             (": approvals sent to the CAB" if target == "Authorize" else ""))


def calendar(changes):
    now = rules.now()
    span = st.segmented_control("Range", ["Next 14 days", "Last 30 days + next 30"], default="Next 14 days",
                                key="cal_range", label_visibility="collapsed") or "Next 14 days"
    lo, hi = (now - timedelta(days=1), now + timedelta(days=14)) if span == "Next 14 days" else \
        (now - timedelta(days=30), now + timedelta(days=30))
    df = changes[changes["planned_start"].notna() & (changes["planned_end"] >= lo) & (changes["planned_start"] <= hi) &
                 (changes["state"] != "Canceled")].copy()
    if df.empty:
        st.info("No changes in this range.")
        return
    df["label"] = df["id"].map(lambda i: rules.number("change", i)) + " · " + df["title"].str.slice(0, 45)
    df["end_show"] = df[["planned_end", "planned_start"]].max(axis=1).where(
        (df["planned_end"] - df["planned_start"]) > timedelta(hours=12), df["planned_start"] + timedelta(hours=12))
    colours = {"Normal": rules.HEX["blue"], "Standard": rules.HEX["green"], "Emergency": rules.HEX["red"]}
    pick = alt.selection_point(name="pick", fields=["id"])
    bars = alt.Chart(df).mark_bar(cornerRadius=3, height=18, cursor="pointer").encode(
        x=alt.X("planned_start:T", title=None, scale=alt.Scale(domain=[lo, hi])), x2="end_show:T",
        y=alt.Y("label:N", title=None, sort=alt.SortField("planned_start"), axis=alt.Axis(labelLimit=330, labelOverlap=False)),
        color=alt.Color("change_type:N", title=None, legend=alt.Legend(orient="bottom"),
                        scale=alt.Scale(domain=list(colours), range=list(colours.values()))),
        tooltip=[alt.Tooltip("label:N", title="Change"), alt.Tooltip("state:N"), alt.Tooltip("risk:N"),
                 alt.Tooltip("planned_start:T", format="%a %d %b %I:%M %p", title="Start"),
                 alt.Tooltip("planned_end:T", format="%a %d %b %I:%M %p", title="End")],
    ).add_params(pick)
    today = alt.Chart(pd.DataFrame({"t": [now]})).mark_rule(color=rules.HEX["orange"], strokeDash=[4, 3]).encode(x="t:T")
    freeze = pd.DataFrame([{"s": d, "e": d + timedelta(days=1)} for d in pd.date_range(lo.date(), hi.date())
                           if rules.blackout_reason(d.to_pydatetime(), d.to_pydatetime())])
    layers = [bars, today]
    if not freeze.empty:
        layers.insert(0, alt.Chart(freeze).mark_rect(color="#FEE2E2", opacity=0.6).encode(x="s:T", x2="e:T"))
    chart = alt.layer(*layers).properties(height=40 + 34 * len(df))

    def clicked():
        sel = st.session_state["chg_cal"]["selection"]["pick"]
        if sel:
            ui.open_change(sel[0]["id"])

    st.altair_chart(chart, key="chg_cal", on_select=clicked, width="stretch")
    st.caption("Click a bar to open the change. Pink = change freeze (month-end close, Christmas). "
               "Dashed orange line = now.")


def change_list():
    head, b1, b2 = st.columns([3.5, 1, 1], vertical_alignment="bottom")
    head.title("🔁 Changes")
    if b1.button("➕ New change", type="primary", width="stretch"):
        new_change_dialog()
    changes = itsm.get_changes()
    open_c = changes[changes["state"].isin(rules.CHANGE_OPEN)]
    closed = changes[changes["state"] == "Closed"]
    c = st.columns(4)
    c[0].metric("Open changes", len(open_c))
    c[1].metric("Awaiting CAB", int((changes["state"] == "Authorize").sum()))
    c[2].metric("Scheduled next 7 days", int(((changes["state"] == "Scheduled") &
                                              (changes["planned_start"] <= rules.now() + timedelta(days=7))).sum()))
    success = (closed["close_code"] == "Successful").mean() * 100 if len(closed) else 0
    c[3].metric("Change success rate", f"{success:.0f}%", help="Closed changes with close code 'Successful'")

    tab_list, tab_cal, tab_std = st.tabs(["📋 List", "📅 Change calendar", "📦 Standard change catalog"])
    with tab_list:
        view = st.segmented_control("View", ["Open", "Awaiting CAB", "Closed", "All"], default="Open", key="chg_view",
                                    label_visibility="collapsed") or "Open"
        shown = {"Open": open_c, "Awaiting CAB": changes[changes["state"] == "Authorize"], "Closed": closed,
                 "All": changes}[view].sort_values("planned_start", ascending=view == "Open")
        ui.clickable_table(pd.DataFrame({
            "Number": shown["id"].map(lambda i: rules.number("change", i)),
            "Short description": shown["title"],
            "Type": shown["change_type"],
            "State": shown["state"],
            "Risk": shown["risk"],
            "Assignment group": shown["assignment_group"],
            "Planned start": shown["planned_start"].map(ui.short_time),
            "Close code": shown["close_code"].fillna(""),
        }), shown["id"], ui.open_change, key="tbl_changes", height=ui.table_height(len(shown)))
    with tab_cal:
        calendar(changes)
    with tab_std:
        st.caption("Pre-approved, low-risk changes. They skip assessment and CAB approval.")
        for i, tpl in enumerate(rules.STANDARD_CHANGES):
            with st.container(border=True):
                a, b = st.columns([5, 1], vertical_alignment="center")
                a.markdown(f"**{tpl['name']}**  \n:gray[{tpl['group']} · {tpl['ci']} · about {tpl['hours']:g} h]  \n{tpl['plan']}")
                if b.button("Use template", key=f"std_{i}", width="stretch"):
                    new_change_dialog(template=tpl)


def detail(change_id):
    c = itsm.get_change(change_id)
    if c is None:
        st.session_state["open_change"] = None
        st.rerun()
    cid = int(c.id)
    agent = st.session_state["agent"]
    ui.back_button("Back to changes", "open_change")
    st.title(f"{rules.number('change', cid)} · {c.title}")
    st.markdown(f"{ui.badge(c.change_type, {'Normal': 'blue', 'Standard': 'green', 'Emergency': 'red'}[c.change_type])} "
                f"{ui.state_badge(c.state)} {ui.badge('Risk ' + c.risk, rules.STATE_COLOURS[c.risk])} "
                + (f"{ui.badge(c.close_code, 'green' if c.close_code == 'Successful' else 'orange' if 'issues' in c.close_code else 'red')} " if c.close_code else "")
                + f":gray[requested by {c.requested_by} · {ui.time_ago(c.created_at)}]")
    ui.stage_bar(rules.CHANGE_FLOW[c.change_type] + (["Canceled"] if c.state == "Canceled" else []), c.state)

    target = rules.next_change_state(c.change_type, c.state)
    b = st.columns(4)
    if c.state == "Authorize":
        b[0].button("⏳ Waiting for approvals", disabled=True, width="stretch")
    elif target == "Closed":
        if b[0].button("✅ Close change", type="primary", width="stretch"):
            close_dialog(cid)
    elif target:
        b[0].button(f"➡️ {NEXT_LABEL[target]}", type="primary", on_click=advance, args=(cid,), width="stretch")
    if c.state in rules.CHANGE_OPEN and c.state not in ("Implement", "Review") and b[1].button("✕ Cancel", width="stretch"):
        cancel_dialog(cid)

    for issue in itsm.change_conflicts(c):
        if c.state in rules.CHANGE_OPEN:
            st.warning(f"⚠️ Conflict: {issue}")

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            ui.section_label("Planning")
            st.markdown(f"**Description / justification:** {c.description or '—'}")
            st.markdown(f"**Planned:** {ui.short_time(c.planned_start)} → {ui.short_time(c.planned_end)}"
                        + (f"  \n**Actual:** {ui.short_time(c.actual_start)} → {ui.short_time(c.actual_end)}"
                           if pd.notna(c.actual_start) else ""))
            for label, text in (("Implementation plan", c.implementation_plan), ("Back-out plan", c.backout_plan),
                                ("Test plan", c.test_plan)):
                st.markdown(f"**{label}:** {text or '—'}")
            if c.close_notes:
                st.markdown(f"**Close notes:** {c.close_notes}")

        if c.state in ("New", "Assess"):
            with st.container(border=True):
                ui.section_label("Edit schedule")
                version = int(c.updated_at.timestamp())
                d1, d2, d3 = st.columns(3)
                day = d1.date_input("Date", value=c.planned_start.date(), key=f"cd_{cid}_{version}")
                st_t = d2.time_input("Start", value=c.planned_start.time(), key=f"ct_{cid}_{version}")
                dur = d3.number_input("Hours", 0.5, 48.0, max(0.5, (c.planned_end - c.planned_start).total_seconds() / 3600),
                                      0.5, key=f"ch_{cid}_{version}")
                if st.button("Save schedule"):
                    start = datetime.combine(day, st_t)
                    itsm.update_change(cid, agent, planned_start=start, planned_end=start + timedelta(hours=dur))
                    ui.flash("Schedule updated")
                    st.rerun()

        approvals = itsm.get_approvals("change", cid)
        with st.container(border=True):
            ui.section_label("Approvals" + (" (CAB)" if c.change_type == "Normal" else " (ECAB)" if c.change_type == "Emergency" else ""))
            if approvals.empty:
                st.caption("Standard change: pre-approved." if c.change_type == "Standard" else
                           "Approvals are requested when the change moves to Authorize.")
            else:
                st.dataframe(pd.DataFrame({
                    "Approver": approvals["approver"], "State": approvals["state"],
                    "Comments": approvals["comments"].fillna(""), "Decided": approvals["decided_at"].map(ui.short_time)}),
                    hide_index=True, width="stretch")
                st.caption("Approvers decide in **My approvals** (switch persona in the sidebar).")

        with st.container(border=True):
            ui.section_label("History")
            ui.timeline(db.get_activity("change", cid))

    with side:
        with st.container(border=True):
            ui.section_label("Ownership")
            st.markdown(f"**Group:** {c.assignment_group}  \n**Assigned to:** {c.assigned_to}  \n**Requested by:** {c.requested_by}")
        with st.container(border=True):
            ui.section_label("Risk")
            st.markdown(f"{ui.state_badge(c.risk)} score {int(c.risk_score)} · impact {c.impact}")
            st.caption("Score from the risk questionnaire: 0-2 Low, 3-5 Moderate, 6+ High.")
        with st.container(border=True):
            ui.section_label("Affected CI and services")
            if pd.isna(c.ci_id):
                st.caption("No CI set.")
            else:
                st.button(f"🧩 {db.ci_name(c.ci_id)}", key="chg_ci", type="tertiary", on_click=ui.open_ci,
                          args=(int(c.ci_id),))
                cis = itsm.get_cis().set_index("id")
                ups = sorted(itsm.impacted_by(c.ci_id))
                st.caption(f"{len(ups)} CI(s) depend on it:")
                for u in ups[:8]:
                    st.markdown(f"↑ {rules.CI_ICONS[cis.loc[u, 'ci_class']]} {cis.loc[u, 'name']}")
        tickets = db.get_tickets()
        caused = tickets[tickets["change_id"] == cid]
        with st.container(border=True):
            ui.section_label(f"Incidents caused by this change ({len(caused)})")
            if caused.empty:
                st.caption("None 👍")
            for t in caused.itertuples():
                st.button(f"🎫 {db.ticket_number(t.id)} · {t.title}", key=f"caused_{t.id}", type="tertiary",
                          on_click=ui.open_ticket, args=(t.id,))
        if pd.notna(c.problem_id):
            with st.container(border=True):
                ui.section_label("Fixes problem")
                p = itsm.get_problem(c.problem_id)
                st.button(f"🔍 {rules.number('problem', p.id)} · {p.title}", key="chg_prb", type="tertiary",
                          on_click=ui.open_problem, args=(int(p.id),))


def render():
    if st.session_state.get("open_change"):
        detail(st.session_state["open_change"])
    else:
        change_list()
