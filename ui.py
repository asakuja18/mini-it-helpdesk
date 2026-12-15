"""
ui.py
-----
Reusable building blocks for the screens: styling, coloured badges, clickable
tables and charts, page navigation, pop-up messages and the history timeline.

Keeping these in one place means every page looks and behaves the same way.
"""

from datetime import datetime
from functools import partial

import altair as alt
import pandas as pd
import streamlit as st

import helpdesk_rules as rules

# ---------------------------------------------------------------------------
# Styling (small CSS tweaks on top of the theme in .streamlit/config.toml)
# ---------------------------------------------------------------------------
CSS = """
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1400px;}
h1 {font-size: 1.9rem !important; font-weight: 700 !important;}
h3 {font-size: 1.15rem !important;}
[data-testid="stMetricValue"] {font-size: 2.1rem; font-weight: 700;}
[data-testid="stMetricLabel"] p {font-size: 0.85rem; color: #475569; font-weight: 600;}
.section-label {font-size: 0.75rem; font-weight: 700; letter-spacing: .06em;
                text-transform: uppercase; color: #64748B; margin: 0 0 .2rem 0;}
.timeline-note {background: #F8FAFC; border-left: 3px solid #CBD5E1;
                padding: .35rem .7rem; margin: .25rem 0 0 0; border-radius: 4px;}
.timeline-note.resolution {border-left-color: #16A34A; background: #F0FDF4;}
.small-muted {color: #64748B; font-size: .85rem;}
[data-testid="stBaseButton-tertiary"] {justify-content: flex-start; text-align: left; padding-left: 0;}
[data-testid="stBaseButton-tertiary"] p {text-align: left;}
</style>
"""


def apply_style():
    st.markdown(CSS, unsafe_allow_html=True)


def section_label(text):
    """Small grey uppercase heading, like the ones in real admin tools."""
    st.markdown(f'<p class="section-label">{text}</p>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Badges - coloured labels written with Streamlit's markdown syntax :red-badge[P1]
# ---------------------------------------------------------------------------
def badge(text, colour):
    return f":{colour}-badge[{text}]"


def priority_badge(priority):
    return badge(priority, rules.PRIORITY_COLOURS[priority])


def status_badge(status):
    return badge(status, rules.STATUS_COLOURS[status])


def sla_badge(sla):
    return badge(f"SLA {sla}", rules.SLA_COLOURS[sla])


def asset_status_badge(status):
    return badge(status, rules.ASSET_STATUS_COLOURS[status])


# ---------------------------------------------------------------------------
# Navigation between pages
# A click can't switch page directly while Streamlit is drawing, so we leave a
# note ("_goto") and app.py switches page at the start of the next run.
# ---------------------------------------------------------------------------
TICKET_FILTER_DEFAULTS = {
    "f_view": "All open",
    "f_priority": rules.PRIORITIES,
    "f_status": rules.TICKET_STATUSES,
    "f_tech": rules.TECHNICIANS,
    "f_category": rules.TICKET_CATEGORIES,
    "f_sla": ["Breached", "At risk", "On track", "Met"],
    "f_search": "",
}
ASSET_FILTER_DEFAULTS = {
    "a_type": rules.ASSET_TYPES,
    "a_status": rules.ASSET_STATUSES,
    "a_search": "",
}


def navigate(page, **state):
    st.session_state.update(state)
    st.session_state["_goto"] = page
    st.session_state["_keep_detail"] = True  # don't close the record we're opening


def show_tickets(**filters):
    """Open the ticket queue with filters, e.g. show_tickets(f_priority=["P1"])."""
    navigate("tickets", open_ticket=None, **{**TICKET_FILTER_DEFAULTS, **filters})


def show_assets(**filters):
    navigate("assets", open_asset=None, **{**ASSET_FILTER_DEFAULTS, **filters})


def open_ticket(ticket_id):
    navigate("tickets", open_ticket=int(ticket_id))


def open_asset(asset_id):
    navigate("assets", open_asset=int(asset_id))


def open_person(name):
    navigate("people", open_person=name)


def open_checklist(checklist_id):
    navigate("onboarding", open_checklist=int(checklist_id))


def close(detail_key):
    """'← Back' buttons: close the open record and show the list again."""
    st.session_state[detail_key] = None


def back_button(label, detail_key):
    st.button(f"← {label}", type="tertiary", on_click=close, args=(detail_key,))


def person_link(name, key):
    """A person's name that opens their profile when clicked."""
    if not name or name == "Unassigned":
        st.markdown(name or "—")
    elif name in rules.AGENTS:
        st.markdown(f"🛠️ {name} :gray[(IT)]")
    else:
        st.button(f"👤 {name}", key=key, type="tertiary", on_click=open_person, args=(name,))


# ---------------------------------------------------------------------------
# Pop-up messages that survive a page reload
# ---------------------------------------------------------------------------
def flash(message, icon="✅"):
    st.session_state["_flash"] = (message, icon)


def show_flash():
    if "_flash" in st.session_state:
        message, icon = st.session_state.pop("_flash")
        st.toast(message, icon=icon)


# ---------------------------------------------------------------------------
# Clickable tables: click a row to open that record
# ---------------------------------------------------------------------------
def _row_clicked(key, ids, on_open):
    rows = st.session_state[key]["selection"]["rows"]
    if rows:
        on_open(ids[rows[0]])


def clickable_table(df, ids, on_open, key, column_config=None, height="auto"):
    """
    Show a table where clicking a row runs on_open(id_of_that_row).
      df   - the table to display (already formatted)
      ids  - list of record ids, in the same order as the rows
    """
    if df.empty:
        st.info("Nothing to show here.")
        return
    st.dataframe(
        df, key=key, hide_index=True, width="stretch", height=height,
        column_config=column_config,
        selection_mode="single-row",
        on_select=partial(_row_clicked, key, list(ids), on_open),
    )


# ---------------------------------------------------------------------------
# Clickable bar charts (Altair)
# ---------------------------------------------------------------------------
def _bar_clicked(key, on_click):
    picked = st.session_state[key]["selection"]["pick"]
    if picked:
        on_click(picked[0])


def clickable_bar_chart(data, category, key, on_click, category_title, count_title,
                        horizontal=False, colour=None, colour_map=None, height=260):
    """
    A bar chart where every bar can be clicked.
      data       - a table with one row per bar and a 'count' column
      category   - the column the bars are grouped by (e.g. 'priority')
      on_click   - function that receives the clicked bar, e.g. {"priority": "P2"}
      colour     - optional second column to stack/colour by (e.g. 'asset_type')
      colour_map - optional {value: colour name} to colour bars, e.g. P1 = red
    """
    fields = [category] + ([colour] if colour else [])
    pick = alt.selection_point(name="pick", fields=fields)  # remembers what was clicked

    category_axis = alt.Y if horizontal else alt.X
    count_axis = alt.X if horizontal else alt.Y
    chart = (
        alt.Chart(data, height=height)
        .mark_bar(cursor="pointer", cornerRadius=3)  # hand cursor = looks clickable
        .encode(
            category_axis(f"{category}:N", title=category_title, sort=None,
                          axis=alt.Axis(labelAngle=0, labelLimit=160)),
            count_axis("count:Q", title=count_title, axis=alt.Axis(tickMinStep=1)),
            tooltip=fields + ["count"],
        )
        .add_params(pick)
    )
    if colour:
        chart = chart.encode(color=alt.Color(f"{colour}:N", title=None,
                                             legend=alt.Legend(orient="bottom")))
    elif colour_map:
        chart = chart.encode(color=alt.Color(
            f"{category}:N", legend=None,
            scale=alt.Scale(domain=list(colour_map), range=[rules.HEX[c] for c in colour_map.values()])))

    st.altair_chart(chart, key=key, width="stretch", on_select=partial(_bar_clicked, key, on_click))


def count_rows(series, order=None, name=None):
    """Turn a column into a small 'value, count' table for a chart."""
    counts = series.value_counts()
    if order is not None:
        counts = counts.reindex(order, fill_value=0)
    return counts.rename_axis(name or series.name).reset_index(name="count")


# ---------------------------------------------------------------------------
# KPI cards (dashboard numbers you can click)
# ---------------------------------------------------------------------------
def kpi_card(column, label, value, caption, key, on_click, kwargs=None):
    with column.container(border=True):
        st.metric(label, value)
        st.caption(caption)
        st.button("View →", key=key, on_click=on_click, kwargs=kwargs or {}, type="tertiary")


# ---------------------------------------------------------------------------
# History timeline
# ---------------------------------------------------------------------------
ACTIVITY_ICONS = {
    "created": "🆕", "status": "🔄", "assigned": "👤", "note": "💬", "resolution": "✅",
    "priority": "⚡", "impact": "📊", "urgency": "⏱️", "task": "☑️", "completed": "🎉",
}


def time_ago(when, now=None):
    now = now or rules.now()
    seconds = (now - when).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    days = int(seconds // 86400)
    return "yesterday" if days == 1 else f"{days} days ago"


def timeline(activity, show_entity=False):
    """Draw a history list: icon, who, when, and what happened."""
    if activity.empty:
        st.caption("No history yet.")
        return
    for row in activity.itertuples():
        icon = ACTIVITY_ICONS.get(row.kind, "•")
        when = f"{time_ago(row.at)} · {row.at:%d %b, %I:%M %p}"
        st.markdown(f"{icon} **{row.actor}** :gray[· {when}]")
        if row.kind in ("note", "resolution"):
            extra = " resolution" if row.kind == "resolution" else ""
            label = "Resolution: " if row.kind == "resolution" else ""
            text = (row.message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
            st.markdown(f'<div class="timeline-note{extra}">{label}{text}</div>', unsafe_allow_html=True)
        else:
            st.markdown(f":gray[{row.message}]")


def recent_activity_feed(activity, asset_tags, checklist_refs):
    """Activity across the whole system, each line clickable to open the record."""
    for row in activity.itertuples():
        icon = ACTIVITY_ICONS.get(row.kind, "•")
        if row.entity == "ticket":
            ref, action = f"INC{int(row.entity_id):04d}", partial(open_ticket, row.entity_id)
        elif row.entity == "asset":
            ref, action = asset_tags.get(int(row.entity_id), "Asset"), partial(open_asset, row.entity_id)
        elif row.entity == "checklist":
            ref = checklist_refs.get(int(row.entity_id), "Checklist")
            action = partial(open_checklist, row.entity_id)
        else:
            ref, action = row.entity_id, partial(open_person, row.entity_id)
        c1, c2, c3 = st.columns([1.3, 6, 1.2], vertical_alignment="center")
        c1.button(ref, key=f"feed_{row.id}", on_click=action, type="tertiary")
        c2.markdown(f"{icon} **{row.actor}** · {row.message}")
        c3.markdown(f":gray[{time_ago(row.at)}]")
