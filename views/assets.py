"""
Assets page: the asset register, the asset detail screen (assign, return,
repair, retire) and the 'Add asset' pop-up form.
"""

from datetime import date

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import ui


def warranty_end(row):
    """Hardware has a 3-year warranty. Licences renew every year."""
    years = 1 if row.asset_type == "Licence" else rules.WARRANTY_YEARS
    return row.purchase_date + pd.DateOffset(years=years)


def add_asset_columns(assets):
    df = assets.copy()
    now = pd.Timestamp(rules.now())
    df["age_years"] = ((now - df["purchase_date"]).dt.days / 365).round(1)
    df["warranty_end"] = [warranty_end(r) for r in df.itertuples()]
    df["warranty"] = ["Active" if end > now else "Expired" for end in df["warranty_end"]]
    return df


# ---------------------------------------------------------------------------
# Pop-up form
# ---------------------------------------------------------------------------
@st.dialog("Add asset", width="large")
def add_asset_dialog():
    staff = db.get_staff()["name"].tolist()
    c1, c2 = st.columns(2)
    asset_type = c1.selectbox("Type", rules.ASSET_TYPES)
    model = c2.text_input("Model / product *", placeholder="e.g. Dell Latitude 5440")
    serial = c1.text_input("Serial number", placeholder="e.g. 5CD1234XYZ")
    purchased = c2.date_input("Purchase date", value=rules.now().date(), max_value=date.today(),
                              format="DD/MM/YYYY")
    holder = c1.selectbox("Assign to", ["— keep in stock —"] + staff)
    st.caption(f"Asset tag will be **{db.next_asset_tag(asset_type)}**")

    if st.button("Add asset", type="primary", width="stretch"):
        if not model.strip():
            st.error("Please enter a model.")
            return
        holder = None if holder.startswith("—") else holder
        status = "In use" if holder else "In stock"
        asset_id, tag = db.add_asset(asset_type, model.strip(), holder, status, purchased,
                                     serial.strip(), actor=st.session_state["agent"])
        ui.flash(f"{tag} added to the register")
        ui.open_asset(asset_id)
        st.rerun()


# ---------------------------------------------------------------------------
# Actions (button callbacks)
# ---------------------------------------------------------------------------
def change(asset_id, holder, status, message):
    error = rules.check_asset(status, holder)
    if error:
        ui.flash(error, "⚠️")
        return
    db.update_asset(asset_id, holder, status, st.session_state["agent"])
    ui.flash(message)


def assign_from_box(asset_id, key, tag):
    person = st.session_state.get(key)
    if person:
        change(asset_id, person, "In use", f"{tag} assigned to {person}")
    else:
        ui.flash("Choose a person first.", "⚠️")


# ---------------------------------------------------------------------------
# Register (list)
# ---------------------------------------------------------------------------
def register(assets):
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("💻 Assets")
    if button.button("➕ Add asset", type="primary", width="stretch"):
        add_asset_dialog()

    # Summary tiles - click to filter
    cols = st.columns(4)
    for col, status in zip(cols, rules.ASSET_STATUSES):
        count = int((assets["status"] == status).sum())
        col.button(f"{rules.ASSET_STATUS_ICONS[status]} {status}: **{count}**", key=f"tile_{status}",
                   width="stretch", on_click=ui.show_assets, kwargs={"a_status": [status]})

    for key, value in ui.ASSET_FILTER_DEFAULTS.items():
        st.session_state.setdefault(key, value)
    f1, f2, f3 = st.columns([2, 2, 3])
    types = f1.multiselect("Type", rules.ASSET_TYPES, key="a_type")
    statuses = f2.multiselect("Status", rules.ASSET_STATUSES, key="a_status")
    search = f3.text_input("Search", key="a_search", placeholder="🔍 Tag, model, serial or person…")

    shown = assets[assets["asset_type"].isin(types) & assets["status"].isin(statuses)]
    if search:
        text = (shown["asset_tag"] + " " + shown["model"] + " " + shown["serial_number"].fillna("")
                + " " + shown["assigned_to"].fillna(""))
        shown = shown[text.str.contains(search, case=False, regex=False)]

    st.caption(f"**{len(shown)}** assets · click a row to open it")
    ui.clickable_table(
        pd.DataFrame({
            "Tag": shown["asset_tag"],
            "Type": shown["asset_type"].map(lambda t: f"{rules.ASSET_TYPE_ICONS[t]} {t}"),
            "Model": shown["model"],
            "Assigned to": shown["assigned_to"].fillna("—"),
            "Status": shown["status"].map(lambda s: f"{rules.ASSET_STATUS_ICONS[s]} {s}"),
            "Purchased": shown["purchase_date"].dt.date,
            "Age (yrs)": shown["age_years"],
            "Warranty": shown["warranty"].map(lambda w: "✅ Active" if w == "Active" else "⚠️ Expired"),
        }),
        shown["id"], ui.open_asset, key="tbl_assets", height=min(38 + 35 * len(shown), 620),
        column_config={"Purchased": st.column_config.DateColumn(format="DD MMM YYYY")},
    )


# ---------------------------------------------------------------------------
# Asset detail screen
# ---------------------------------------------------------------------------
def detail(assets, asset_id):
    match = assets[assets["id"] == asset_id]
    if match.empty:
        st.session_state["open_asset"] = None
        st.rerun()
    a = match.iloc[0]
    aid = int(a.id)
    holder = a.assigned_to if isinstance(a.assigned_to, str) else None  # empty cells come back as NaN

    ui.back_button("Back to assets", "open_asset")
    st.title(f"{rules.ASSET_TYPE_ICONS[a.asset_type]} {a.asset_tag} · {a.model}")
    warranty_colour = "green" if a.warranty == "Active" else "orange"
    st.markdown(f"{ui.asset_status_badge(a.status)} {ui.badge(a.asset_type, 'gray')} "
                f"{ui.badge('Warranty ' + a.warranty, warranty_colour)}")

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            ui.section_label("Actions")
            staff = db.get_staff()["name"].tolist()
            if a.status in ("In stock", "In use"):
                choices = [s for s in staff if s != holder]
                label = "Reassign to" if a.status == "In use" else "Assign to"
                c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
                box_key = f"assign_box_{aid}_{holder}_{a.status}"  # new box after every change
                c1.selectbox(label, choices, key=box_key, index=None, placeholder="Choose a person…")
                c2.button("Assign", type="primary", width="stretch", on_click=assign_from_box,
                          args=(aid, box_key, a.asset_tag))

            # Only show the actions that make sense for the current status.
            tag = a.asset_tag
            options = {
                "In use": [("📥 Return to stock", "In stock", f"{tag} returned to stock"),
                           ("🔧 Send to repair", "Repair", f"{tag} sent to repair")],
                "In stock": [("🔧 Send to repair", "Repair", f"{tag} sent to repair"),
                             ("🗑️ Retire", "Retired", f"{tag} retired")],
                "Repair": [("✅ Repaired → stock", "In stock", f"{tag} back in stock"),
                           ("🗑️ Retire", "Retired", f"{tag} retired")],
                "Retired": [("♻️ Restore to stock", "In stock", f"{tag} restored to stock")],
            }[a.status]
            for col, (label, new_status, message) in zip(st.columns(3), options):
                col.button(label, width="stretch", on_click=change, args=(aid, None, new_status, message))

        with st.container(border=True):
            ui.section_label("History")
            ui.timeline(db.get_activity("asset", aid))

    with side:
        with st.container(border=True):
            ui.section_label("Details")
            st.markdown(
                f"**Asset tag:** {a.asset_tag}  \n"
                f"**Serial number:** {a.serial_number or '—'}  \n"
                f"**Purchased:** {a.purchase_date:%d %b %Y} ({a.age_years} yrs)  \n"
                f"**Warranty until:** {a.warranty_end:%d %b %Y}"
            )
            if a.asset_type != "Licence" and a.age_years >= 4:
                st.warning("Over 4 years old - due for replacement.", icon="♻️")

        with st.container(border=True):
            ui.section_label("Assigned to")
            if holder:
                ui.person_link(holder, key="holder_link")
                person = db.get_person(holder)
                if person is not None:
                    st.markdown(f"{person.job_title} · {person.department}")
            else:
                st.caption("Not assigned to anyone.")

        if holder:
            with st.container(border=True):
                ui.section_label(f"{holder.split()[0]}'s open incidents")
                tickets = db.get_tickets()
                theirs = tickets[(tickets["requester"] == holder) & tickets["status"].isin(rules.OPEN_STATUSES)]
                if theirs.empty:
                    st.caption("No open incidents.")
                for t in theirs.itertuples():
                    st.button(f"{db.ticket_number(t.id)} · {t.title}", key=f"at_{t.id}", type="tertiary",
                              on_click=ui.open_ticket, args=(t.id,))


def render():
    assets = add_asset_columns(db.get_assets())
    if st.session_state.get("open_asset"):
        detail(assets, st.session_state["open_asset"])
    else:
        register(assets)
