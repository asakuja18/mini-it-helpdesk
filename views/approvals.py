"""
My approvals: managers approve catalog requests for their team, CAB members approve changes.
The system administrator can see every pending approval and act on behalf of the approver
(recorded as "on behalf of" in the history, like ServiceNow's delegation).
"""

import pandas as pd
import streamlit as st

import helpdesk_rules as rules
import itsm
import ui


def decide(approval_id, decision, key):
    comment = st.session_state.get(key, "").strip()
    if decision == "Rejected" and not comment:
        ui.flash("Add a comment to explain the rejection.", "⚠️")
        return
    itsm.decide(approval_id, decision, st.session_state["agent"], comment)
    ui.flash(f"{decision}", "✅" if decision == "Approved" else "✕")


def approval_card(a):
    with st.container(border=True):
        if a.entity == "ritm":
            r = itsm.get_ritm(a.entity_id)
            st.markdown(f"**{rules.number('ritm', a.entity_id)} · {r.icon} {r.item_name}** for **{r.requested_for}**  \n"
                        f":gray[asked {ui.time_ago(a.created_at)} · approver {a.approver} · ${r.price:,.0f}]")
            st.caption(" · ".join(f"{k}: {('Yes' if v is True else 'No' if v is False else v) or '—'}"
                                  for k, v in r.answers.items()))
            st.button("Open request →", key=f"ap_open_{a.id}", type="tertiary", on_click=ui.open_ritm, args=(a.entity_id,))
        else:
            c = itsm.get_change(a.entity_id)
            st.markdown(f"**{rules.number('change', a.entity_id)} · {c.title}**  \n"
                        f"{ui.badge(c.change_type, 'blue')} {ui.state_badge(c.risk)} "
                        f":gray[{ui.short_time(c.planned_start)} → {ui.short_time(c.planned_end)} · approver {a.approver}]")
            st.caption(f"Back-out plan: {c.backout_plan or '—'}")
            for issue in itsm.change_conflicts(c):
                st.warning(f"⚠️ {issue}")
            st.button("Open change →", key=f"ap_open_{a.id}", type="tertiary", on_click=ui.open_change, args=(a.entity_id,))
        key = f"ap_comment_{a.id}"
        st.text_input("Comment", key=key, placeholder="Comment (required to reject)", label_visibility="collapsed")
        x, y, _ = st.columns([1, 1, 3])
        x.button("✅ Approve", key=f"ap_yes_{a.id}", type="primary", on_click=decide, args=(a.id, "Approved", key),
                 width="stretch")
        y.button("✕ Reject", key=f"ap_no_{a.id}", on_click=decide, args=(a.id, "Rejected", key), width="stretch")


def render():
    me = st.session_state["agent"]
    is_admin = "admin" in rules.roles_for(me)
    st.title("🗳️ My approvals")
    pending = itsm.get_approvals(state="Requested")
    mine = pending[pending["approver"] == me]
    others = pending[pending["approver"] != me]
    st.caption("Approve requests for your team and changes on the CAB. Every decision is logged with your name.")

    st.subheader(f"Waiting for you ({len(mine)})")
    if mine.empty:
        st.success("Nothing waiting for you. 🎉")
    for a in mine.itertuples():
        approval_card(a)

    if is_admin and not others.empty:
        st.subheader(f"Waiting for others ({len(others)})")
        st.caption("As an administrator you can act on behalf of an approver (logged as 'on behalf of'). "
                   "Or switch persona in the sidebar to sign in as them.")
        for a in others.itertuples():
            approval_card(a)

    done = itsm.get_approvals(approver=me)
    done = done[done["state"].isin(["Approved", "Rejected"])]
    with st.expander(f"My past decisions ({len(done)})"):
        st.dataframe(pd.DataFrame({
            "Record": [rules.number(e, i) for e, i in zip(done["entity"], done["entity_id"])],
            "Decision": done["state"], "Comments": done["comments"].fillna(""),
            "When": done["decided_at"].map(ui.short_time)}), hide_index=True, width="stretch")
