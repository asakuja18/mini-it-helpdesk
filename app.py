"""
app.py
------
The starting point of the app. It:
  1. sets up the database (and loads demo data if it's empty),
  2. draws the sidebar (menu, "signed in as", reset button),
  3. shows whichever page the user picked.

How Streamlit works in one sentence: every time the user clicks or types,
Streamlit runs this file again from top to bottom and redraws the page.
That's why data lives in the database or st.session_state, not in normal variables.

Run locally with:   streamlit run app.py
"""

import streamlit as st

import database as db
import helpdesk_rules as rules
import ui
from sample_data import load_sample_data
from views import assets, dashboard, onboarding, people, tickets

st.set_page_config(page_title="IT Support Desk", page_icon="🛠️", layout="wide")
ui.apply_style()


# ---------------------------------------------------------------------------
# Start-up: create tables and load fake data if the database is empty.
# @st.cache_resource means "run this only once per server start", not on every click.
# ---------------------------------------------------------------------------
@st.cache_resource
def setup_database():
    db.create_tables()
    if not db.schema_is_current() or db.is_empty():
        load_sample_data()  # also rebuilds a database left over from an older version
    return True


setup_database()


@st.dialog("Reset demo data?")
def reset_dialog():
    st.write("This puts all tickets, assets, people and checklists back to the original demo data. "
             "Changes made by you and other visitors will be lost.")
    if st.button("Yes, reset everything", type="primary", width="stretch"):
        load_sample_data()
        agent = st.session_state.get("agent")
        st.session_state.clear()
        st.session_state["agent"] = agent
        ui.flash("Demo data reset", "🔄")
        st.rerun()


# ---------------------------------------------------------------------------
# Pages (st.navigation builds the sidebar menu for us)
# ---------------------------------------------------------------------------
PAGES = {
    "dashboard": st.Page(dashboard.render, title="Dashboard", icon="📊", url_path="dashboard", default=True),
    "tickets": st.Page(tickets.render, title="Tickets", icon="🎫", url_path="tickets"),
    "assets": st.Page(assets.render, title="Assets", icon="💻", url_path="assets"),
    "people": st.Page(people.render, title="People", icon="👥", url_path="people"),
    "onboarding": st.Page(onboarding.render, title="On/offboarding", icon="🧑‍💼", url_path="onboarding"),
}
current = st.navigation(list(PAGES.values()))

# A click elsewhere asked to open another page (see ui.navigate).
if "_goto" in st.session_state:
    st.switch_page(PAGES[st.session_state.pop("_goto")])

# Opening a page from the sidebar menu shows its list, not the last record you had open.
if st.session_state.get("_last_page") != current.url_path:
    if not st.session_state.pop("_keep_detail", False):
        for key in ["open_ticket", "open_asset", "open_person", "open_checklist"]:
            st.session_state[key] = None
st.session_state["_last_page"] = current.url_path
st.session_state.pop("_keep_detail", None)

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 🛠️ IT Support Desk")
    st.caption("Contoso Pty Ltd · Perth")
    st.selectbox("Signed in as", rules.AGENTS, key="agent",
                 help="Pretend to be any IT technician. Your actions are recorded under this name.")
    open_tickets = db.get_tickets()
    mine = open_tickets[(open_tickets["status"] != "Resolved") & (open_tickets["assigned_to"] == st.session_state["agent"])]
    st.button(f"📥 My open tickets: **{len(mine)}**", type="tertiary",
              on_click=ui.show_tickets, kwargs={"f_view": "Assigned to me"})
    st.divider()
    st.caption("**Demo system with fake data.** Click anything, create tickets, assign laptops, "
               "tick checklists. Changes are shared with other visitors and reset when the app restarts.")
    if st.button("🔄 Reset demo data", width="stretch"):
        reset_dialog()
    st.caption("Built by Ankit with Python, Streamlit & SQLite · "
               "[Source code on GitHub](https://github.com/asakuja18/mini-it-helpdesk)")

ui.show_flash()
current.run()  # draw the chosen page
