"""
app.py
------
The starting point of the app. It:
  1. sets up the database (and loads demo data if it's empty),
  2. works out who is signed in and which roles they have,
  3. builds the menu for those roles (like ServiceNow's role-based navigator),
  4. draws the sidebar (persona switcher, search, notifications) and shows the page.

Every time the user clicks or types, Streamlit runs this file again from top to bottom.
That's why data lives in the database or st.session_state, not in normal variables.

Run locally with:   streamlit run app.py
"""

import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui
from sample_data import load_sample_data
from views import (admin, approvals, assets, changes, cmdb, dashboard, knowledge, major, onboarding, people, portal,
                   problems, reports, requests, search, tickets)

st.set_page_config(page_title="IT Service Management", page_icon="🛠️", layout="wide")
ui.apply_style()


@st.cache_resource(show_spinner="Setting up the demo data (first visit only)…")
def setup_database():
    if not db.schema_is_current() or db.is_empty():
        load_sample_data()  # also rebuilds a database left over from an older version
    return True


setup_database()
rules.set_sla_hours(db.get_sla_definitions())


@st.dialog("Reset demo data?")
def reset_dialog():
    st.write("This puts every record back to the original demo data. Changes made by you and other visitors will be lost.")
    if st.button("Yes, reset everything", type="primary", width="stretch"):
        load_sample_data()
        agent = st.session_state.get("agent")
        st.session_state.clear()
        st.session_state["agent"] = agent
        ui.flash("Demo data reset", "🔄")
        st.rerun()


# ---------------------------------------------------------------------------
# Who is signed in? (demo: pick any persona)
# ---------------------------------------------------------------------------
PERSONAS = {
    "IT agents": rules.AGENTS,
    "Managers / approvers": ["James Taylor", "Noah Williams", "Sofia Garcia", "Lucas Rossi", "Ryan Murphy"],
    "Employees": ["Olivia Brown", "Aisha Khan", "Ethan Lee", "Mia Thompson", "Daniel Park"],
}
ALL_PERSONAS = [p for group in PERSONAS.values() for p in group]
st.session_state.setdefault("agent", "Ankit Sakuja")
roles = rules.roles_for(st.session_state["agent"])


def persona_label(name):
    r = rules.roles_for(name)
    tag = "admin" if "admin" in r else "IT agent" if "itil" in r else "approver" if "approver" in r else "employee"
    return f"{name} · {tag}"


# ---------------------------------------------------------------------------
# Pages, grouped into menu sections and filtered by role
# ---------------------------------------------------------------------------
PAGE_SPECS = {
    "portal": (portal.render, "Service Portal", "🏠", "portal"),
    "approvals": (approvals.render, "My approvals", "🗳️", "approvals"),
    "dashboard": (dashboard.render, "Agent home", "📊", "dashboard"),
    "tickets": (tickets.render, "Incidents", "🎫", "incidents"),
    "major": (major.render, "Major incidents", "🚨", "major-incidents"),
    "requests": (requests.render, "Requests", "📦", "requests"),
    "problems": (problems.render, "Problems", "🔍", "problems"),
    "changes": (changes.render, "Changes", "🔁", "changes"),
    "knowledge": (knowledge.render, "Knowledge", "📘", "knowledge"),
    "cmdb": (cmdb.render, "CMDB", "🧩", "cmdb"),
    "assets": (assets.render, "Assets", "💻", "assets"),
    "people": (people.render, "People", "👥", "people"),
    "onboarding": (onboarding.render, "On/offboarding", "🧑‍💼", "onboarding"),
    "reports": (reports.render, "Reports", "📈", "reports"),
    "admin": (admin.render, "Admin console", "⚙️", "admin"),
    "search": (search.render, "Search", "🔎", "search"),
}
home = "dashboard" if "itil" in roles else "portal"
P = {key: st.Page(fn, title=title, icon=icon, url_path=url, default=key == home)
     for key, (fn, title, icon, url) in PAGE_SPECS.items()}
sections = {"Self-service": ["portal"] + (["approvals"] if {"approver", "itil"} & set(roles) else [])}
if "itil" in roles:
    sections["Service desk"] = ["dashboard", "tickets", "major", "requests"]
    sections["Service management"] = ["problems", "changes", "knowledge"]
    sections["Configuration"] = ["cmdb", "assets"]
    sections["People"] = ["people", "onboarding"]
    sections["Insights"] = ["reports"] + (["admin"] if "admin" in roles else [])
allowed = {key for keys in sections.values() for key in keys} | {"search"}
menu = {name: [P[k] for k in keys] for name, keys in sections.items()}
menu[""] = [P["search"]]
current = st.navigation(menu, position="sidebar", expanded=True)

if "_goto" in st.session_state:
    target = st.session_state.pop("_goto")
    if target in allowed:
        st.switch_page(P[target])

if st.session_state.get("_last_page") != current.url_path:
    if not st.session_state.pop("_keep_detail", False):
        for key in ui.DETAIL_KEYS:
            st.session_state[key] = None
        if current.url_path == "portal":
            st.session_state["portal_view"] = "home"
st.session_state["_last_page"] = current.url_path
st.session_state.pop("_keep_detail", None)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
def persona_changed():
    for key in ui.DETAIL_KEYS:
        st.session_state[key] = None
    st.session_state["portal_view"] = "home"
    st.session_state["_goto"] = "dashboard" if "itil" in rules.roles_for(st.session_state["agent"]) else "portal"
    st.session_state["_keep_detail"] = True


def run_search():
    text = st.session_state.get("global_search", "").strip()
    parsed = rules.parse_number(text) if text else None
    hits = itsm.search(text) if parsed else None
    if parsed and hits is not None and not hits.empty and hits.iloc[0]["title"] == "Exact number match":
        ui.open_record(hits.iloc[0]["kind"], int(hits.iloc[0]["id"]))
    elif text:
        ui.navigate("search")


with st.sidebar:
    st.markdown("## 🛠️ Contoso IT Services")
    st.caption("ServiceNow-style ITSM demo · Perth")
    st.selectbox("Signed in as", ALL_PERSONAS, key="agent", format_func=persona_label, on_change=persona_changed,
                 help="Switch persona to see the system as an IT agent, an approving manager or an employee.")
    st.text_input("Search", key="global_search", placeholder="🔎 Search or type INC0010049", on_change=run_search,
                  label_visibility="collapsed")
    me = st.session_state["agent"]
    notes = db.get_notifications(me, limit=30)
    unread = int((notes["is_read"] == 0).sum())
    with st.popover(f"🔔 Notifications{f' ({unread} new)' if unread else ''}", width="stretch"):
        if notes.empty:
            st.caption("No notifications.")
        for n in notes.head(12).itertuples():
            st.markdown(f"{'🔵 ' if not n.is_read else ''}**{n.subject}**  \n:gray[{ui.time_ago(n.at)} · {n.body or ''}]")
            if n.entity in ("ticket", "change", "ritm", "kb") and n.entity_id:
                st.button("Open", key=f"nt_{n.id}", type="tertiary", on_click=ui.open_record,
                          args=(n.entity, int(n.entity_id)))
        if unread:
            st.button("Mark all as read", on_click=db.mark_notifications_read, args=(me,))
    pending = len(itsm.get_approvals(approver=me, state="Requested"))
    if pending:
        st.button(f"🗳️ **{pending}** approval(s) waiting", type="tertiary", on_click=ui.navigate, args=("approvals",))
    if "itil" in roles:
        mine = db.get_tickets()
        mine = mine[mine["status"].isin(rules.OPEN_STATUSES) & (mine["assigned_to"] == me)]
        st.button(f"📥 My open incidents: **{len(mine)}**", type="tertiary",
                  on_click=ui.show_tickets, kwargs={"f_view": "Assigned to me"})
    st.divider()
    st.caption("**Demo system with fake data.** Switch persona, raise incidents, order from the catalog, approve "
               "changes. Changes are shared with other visitors and reset when the app restarts.")
    if st.button("🔄 Reset demo data", width="stretch"):
        reset_dialog()
    st.caption("Built by Ankit with Python, Streamlit & SQLite · "
               "[Source code on GitHub](https://github.com/asakuja18/mini-it-helpdesk)")

ui.show_flash()
current.run()
