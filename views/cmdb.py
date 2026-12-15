"""
CMDB (configuration management database): the IT services, apps, servers and network
devices the business relies on, and how they depend on each other.

The relationships power impact analysis: "if this server goes down, which business
services break?" - used by incidents, major incidents and change risk.
"""

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui

CLASS_COLOURS = {"Business service": "#DBEAFE", "Application": "#EDE9FE", "Cloud service": "#E0F2FE",
                 "Server": "#DCFCE7", "Database": "#FEF9C3", "Network device": "#FFEDD5"}
STATUS_BORDER = {"Operational": "#94A3B8", "Degraded": "#EA580C", "Non-operational": "#DC2626", "Retired": "#CBD5E1"}


def dot(cis, rels, highlight=None, affected=()):
    """Build a Graphviz diagram (DOT language). Streamlit draws it with st.graphviz_chart."""
    lines = ['digraph G { rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", '
             'fontname="Helvetica", fontsize=10, penwidth=1.5]; edge [fontname="Helvetica", fontsize=8, color="#94A3B8"];']
    for c in cis.itertuples():
        width = 3 if c.id == highlight else 1.5
        colour = "#2563EB" if c.id == highlight else "#DC2626" if c.id in affected else STATUS_BORDER[c.status]
        name = c.name.replace('"', "'")
        lines.append(f'n{c.id} [label="{rules.CI_ICONS[c.ci_class]} {name}\\n{c.ci_class}", '
                     f'fillcolor="{CLASS_COLOURS[c.ci_class]}", color="{colour}", penwidth={width}];')
    ids = set(cis["id"])
    for r in rels.itertuples():
        if r.parent_id in ids and r.child_id in ids:
            lines.append(f'n{r.parent_id} -> n{r.child_id} [label="{r.rel_type}"];')
    return "\n".join(lines) + "}"


@st.dialog("New configuration item", width="large")
def new_ci_dialog():
    name = st.text_input("Name *")
    c1, c2 = st.columns(2)
    cls = c1.selectbox("Class", rules.CI_CLASSES)
    group = c2.selectbox("Support group", rules.GROUP_NAMES)
    crit = c1.selectbox("Criticality", ["High", "Medium", "Low"], index=1)
    owner = c2.text_input("Owner")
    ip = c1.text_input("IP address")
    os_ = c2.text_input("Operating system / version")
    desc = st.text_area("Description")
    if st.button("Create", type="primary", width="stretch"):
        if not name.strip() or itsm.ci_id_by_name(name.strip()):
            st.error("Enter a unique name.")
            return
        cid = itsm.add_ci(name.strip(), cls, group, st.session_state["agent"], criticality=crit, owner=owner,
                          ip_address=ip, os=os_, description=desc)
        ui.flash(f"{name} added to the CMDB")
        ui.open_ci(cid)
        st.rerun()


@st.dialog("Add relationship")
def rel_dialog(ci):
    cis = itsm.get_cis()
    others = cis[cis["id"] != ci.id]
    direction = st.radio("Direction", [f"{ci['name']} needs…", f"…needs {ci['name']}"])
    other = st.selectbox("Other CI", others["id"].tolist(), format_func=lambda i: others.set_index("id").loc[i, "name"])
    rel = st.selectbox("Relationship", rules.CI_RELATIONSHIPS)
    if st.button("Add", type="primary", width="stretch"):
        parent, child = (int(ci.id), int(other)) if direction.endswith("needs…") else (int(other), int(ci.id))
        itsm.add_relationship(parent, child, rel, st.session_state["agent"])
        ui.flash("Relationship added")
        st.rerun()


def save(ci_id, version):
    s = st.session_state
    changed = itsm.update_ci(ci_id, s["agent"], status=s[f"ci_st_{ci_id}_{version}"],
                             criticality=s[f"ci_cr_{ci_id}_{version}"], support_group=s[f"ci_gr_{ci_id}_{version}"])
    ui.flash("CI updated" if changed else "Nothing changed")


def ci_list():
    head, button = st.columns([4, 1], vertical_alignment="bottom")
    head.title("🧩 CMDB")
    if button.button("➕ New CI", type="primary", width="stretch"):
        new_ci_dialog()
    cis = itsm.get_cis()
    rels = itsm.get_relationships()
    tickets = db.get_tickets()
    open_inc = tickets[tickets["status"].isin(rules.OPEN_STATUSES)].groupby("ci_id").size()
    c = st.columns(4)
    c[0].metric("Configuration items", len(cis))
    c[1].metric("Relationships", len(rels))
    c[2].metric("Not operational", int((cis["status"] != "Operational").sum()))
    c[3].metric("Business services", int((cis["ci_class"] == "Business service").sum()))
    tab_list, tab_map = st.tabs(["📋 Configuration items", "🗺️ Dependency map"])
    with tab_list:
        classes = st.multiselect("Class", rules.CI_CLASSES, placeholder="All classes", label_visibility="collapsed")
        shown = cis[cis["ci_class"].isin(classes)] if classes else cis
        ui.clickable_table(pd.DataFrame({
            "Name": shown["ci_class"].map(rules.CI_ICONS) + " " + shown["name"], "Class": shown["ci_class"],
            "Status": shown["status"], "Criticality": shown["criticality"], "Support group": shown["support_group"],
            "Open incidents": shown["id"].map(open_inc).fillna(0).astype(int),
            "Depended on by": shown["id"].map(lambda i: len(itsm.impacted_by(i)))}),
            shown["id"], ui.open_ci, key="tbl_cis", height=ui.table_height(len(shown)))
    with tab_map:
        st.caption("Arrows point from a CI to what it needs. Red border = not operational, orange = degraded.")
        st.graphviz_chart(dot(cis, rels), width="stretch")


def detail(ci_id):
    ci = itsm.get_ci(ci_id)
    if ci is None:
        st.session_state["open_ci"] = None
        st.rerun()
    cid = int(ci.id)
    ui.back_button("Back to CMDB", "open_ci")
    st.title(f"{rules.CI_ICONS[ci.ci_class]} {ci['name']}")
    st.markdown(f"{ui.state_badge(ci.status)} {ui.badge(ci.ci_class, 'gray')} {ui.badge('Criticality ' + ci.criticality, rules.STATE_COLOURS.get(ci.criticality, 'gray'))} "
                f":gray[{ci.environment} · supported by {ci.support_group}]")
    if st.button("🔗 Add relationship"):
        rel_dialog(ci)

    cis = itsm.get_cis()
    rels = itsm.get_relationships()
    ups, downs = itsm.impacted_by(cid), itsm.depends_on(cid)
    local = cis[cis["id"].isin(ups | downs | {cid})]

    main, side = st.columns([2, 1], gap="large")
    with main:
        with st.container(border=True):
            ui.section_label("Dependency view")
            st.graphviz_chart(dot(local, rels, highlight=cid, affected=ups), width="stretch")
            st.caption("Blue = this CI. Red = would be affected if this CI fails (impact analysis).")
        tickets = db.get_tickets()
        changes = itsm.get_changes()
        problems = itsm.get_problems()
        t = tickets[(tickets["ci_id"] == cid)].sort_values("created_at", ascending=False)
        ch = changes[changes["ci_id"] == cid].sort_values("planned_start", ascending=False)
        pr = problems[problems["ci_id"] == cid]
        tab_i, tab_c, tab_p, tab_h = st.tabs([f"🎫 Incidents ({len(t)})", f"🔁 Changes ({len(ch)})",
                                              f"🔍 Problems ({len(pr)})", "🕑 History"])
        with tab_i:
            ui.clickable_table(pd.DataFrame({"Number": t["id"].map(db.ticket_number), "Short description": t["title"],
                                             "State": t["status"], "Opened": t["created_at"].map(ui.time_ago)}),
                               t["id"], ui.open_ticket, key="tbl_ci_inc", height=ui.table_height(len(t), 320))
        with tab_c:
            ui.clickable_table(pd.DataFrame({"Number": ch["id"].map(lambda i: rules.number("change", i)),
                                             "Short description": ch["title"], "State": ch["state"],
                                             "Planned": ch["planned_start"].map(ui.short_time)}),
                               ch["id"], ui.open_change, key="tbl_ci_chg", height=ui.table_height(len(ch), 320))
        with tab_p:
            ui.clickable_table(pd.DataFrame({"Number": pr["id"].map(lambda i: rules.number("problem", i)),
                                             "Problem": pr["title"], "State": pr["state"]}),
                               pr["id"], ui.open_problem, key="tbl_ci_prb", height=ui.table_height(len(pr), 320))
        with tab_h:
            ui.timeline(db.get_activity("ci", cid))

    with side:
        with st.container(border=True):
            ui.section_label("Attributes")
            version = abs(hash((ci.status, ci.criticality, ci.support_group)))
            st.selectbox("Status", rules.CI_STATUSES, index=rules.CI_STATUSES.index(ci.status), key=f"ci_st_{cid}_{version}")
            st.selectbox("Criticality", ["High", "Medium", "Low"], index=["High", "Medium", "Low"].index(ci.criticality),
                         key=f"ci_cr_{cid}_{version}")
            st.selectbox("Support group", rules.GROUP_NAMES, index=rules.GROUP_NAMES.index(ci.support_group),
                         key=f"ci_gr_{cid}_{version}")
            st.button("Save", type="primary", on_click=save, args=(cid, version))
            details = {"Owner": ci.owner, "IP address": ci.ip_address, "OS / version": ci.os, "Location": ci.location,
                       "Description": ci.description}
            st.markdown("  \n".join(f"**{k}:** {v}" for k, v in details.items() if v and not pd.isna(v)))
        with st.container(border=True):
            ui.section_label(f"Impact analysis: {len(ups)} CI(s) depend on this")
            by_id = cis.set_index("id")
            services = [u for u in ups if by_id.loc[u, "ci_class"] == "Business service"]
            if services:
                st.error("Business services at risk: " + ", ".join(by_id.loc[u, "name"] for u in services))
            for u in sorted(ups):
                st.button(f"↑ {rules.CI_ICONS[by_id.loc[u, 'ci_class']]} {by_id.loc[u, 'name']}", key=f"up_{u}",
                          type="tertiary", on_click=ui.open_ci, args=(int(u),))
            if not ups:
                st.caption("Nothing depends on it.")
        with st.container(border=True):
            ui.section_label(f"Needs ({len(downs)})")
            for d in sorted(downs):
                st.button(f"↓ {rules.CI_ICONS[by_id.loc[d, 'ci_class']]} {by_id.loc[d, 'name']}", key=f"down_{d}",
                          type="tertiary", on_click=ui.open_ci, args=(int(d),))
            if not downs:
                st.caption("No dependencies recorded.")


def render():
    if st.session_state.get("open_ci"):
        detail(st.session_state["open_ci"])
    else:
        ci_list()
