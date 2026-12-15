"""
Reports: ready-made service KPIs plus a simple report builder (pick a table, group by a
field, optionally stack by another, chart or table) with saved reports - similar to
ServiceNow's Report Designer.
"""

import altair as alt
import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui

# Fixed categorical colour order (colour-blind checked), assigned in order, never cycled.
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def bar(df, x, y, colour=None, horizontal=False, height=260, fmt=None, order=None, colour_order=None):
    enc_cat = alt.Y if horizontal else alt.X
    enc_val = alt.X if horizontal else alt.Y
    chart = alt.Chart(df, height=height).mark_bar(cornerRadius=3).encode(
        enc_cat(f"{x}:N", title=None, sort=order, axis=alt.Axis(labelAngle=0, labelLimit=180)),
        enc_val(f"{y}:Q", title=None, axis=alt.Axis(format=fmt) if fmt else alt.Axis(tickMinStep=1)),
        tooltip=[x] + ([colour] if colour else []) + [alt.Tooltip(f"{y}:Q", format=fmt or ",.0f")])
    if colour:
        values = colour_order or df[colour].dropna().unique().tolist()
        if len(values) > len(PALETTE):  # fold the long tail into "Other"
            keep = df.groupby(colour)[y].sum().nlargest(len(PALETTE) - 1).index
            df = df.assign(**{colour: df[colour].where(df[colour].isin(keep), "Other")})
            chart = chart.properties(data=df)
            values = df[colour].unique().tolist()
        chart = chart.encode(color=alt.Color(f"{colour}:N", title=None, legend=alt.Legend(orient="bottom"),
                                             scale=alt.Scale(domain=values, range=PALETTE[:len(values)])))
    else:
        chart = chart.encode(color=alt.value(PALETTE[0]))
    st.altair_chart(chart, width="stretch")


def kpis():
    t = db.tickets_with_sla()
    done = t[t["status"].isin(["Resolved", "Closed"]) & t["resolved_at"].notna()].copy()
    done["hours"] = (done["resolved_at"] - done["created_at"]).dt.total_seconds() / 3600
    changes = itsm.get_changes()
    closed_c = changes[changes["state"] == "Closed"]
    ritms = itsm.get_ritms()
    done_r = ritms[ritms["state"] == "Completed"]

    c = st.columns(6)
    c[0].metric("Mean time to resolve", rules.format_hours(done["hours"].mean()))
    c[1].metric("Resolution SLA met", f"{(done['sla'] == 'Met').mean() * 100:.0f}%")
    c[2].metric("Response SLA met", f"{(t['response_sla'] == 'Met').sum() / max((t['response_sla'] != 'Pending').sum(), 1) * 100:.0f}%")
    c[3].metric("Customer satisfaction", f"{t['csat'].mean():.1f} / 5" if t["csat"].notna().any() else "—",
                help=f"{int(t['csat'].notna().sum())} survey responses")
    c[4].metric("Change success", f"{(closed_c['close_code'] == 'Successful').mean() * 100:.0f}%" if len(closed_c) else "—")
    c[5].metric("Request on-time delivery",
                f"{(done_r['closed_at'] <= done_r['due_at']).mean() * 100:.0f}%" if len(done_r) else "—")

    a, b = st.columns(2, gap="large")
    with a:
        st.subheader("Mean time to resolve by priority (hours)")
        mttr = done.groupby("priority")["hours"].mean().reindex(rules.PRIORITIES).fillna(0).round(1).reset_index()
        target = pd.DataFrame({"priority": rules.PRIORITIES, "target": [rules.SLA_HOURS[p] for p in rules.PRIORITIES]})
        base = alt.Chart(mttr, height=240).mark_bar(cornerRadius=3, color=PALETTE[0]).encode(
            x=alt.X("priority:N", title=None, axis=alt.Axis(labelAngle=0)), y=alt.Y("hours:Q", title=None),
            tooltip=["priority", alt.Tooltip("hours:Q", format=".1f")])
        tick = alt.Chart(target).mark_tick(color=rules.HEX["red"], thickness=2, size=40).encode(
            x="priority:N", y="target:Q", tooltip=[alt.Tooltip("target:Q", title="SLA target (h)")])
        st.altair_chart(base + tick, width="stretch")
        st.caption("Red tick = SLA target.")
    with b:
        st.subheader("Resolution SLA met by assignment group")
        g = done.groupby("assignment_group")["sla"].apply(lambda s: (s == "Met").mean()).reset_index(name="met")
        bar(g.sort_values("met"), "assignment_group", "met", horizontal=True, fmt="%")

    a, b = st.columns(2, gap="large")
    with a:
        st.subheader("Incidents opened per day (last 14 days)")
        days = pd.date_range(end=pd.Timestamp(rules.now()).normalize(), periods=14)
        counts = t["created_at"].dt.normalize().value_counts().reindex(days, fill_value=0)
        df = pd.DataFrame({"day": days, "count": counts.values})
        st.altair_chart(alt.Chart(df, height=240).mark_line(point=True, strokeWidth=2, color=PALETTE[0]).encode(
            x=alt.X("day:T", title=None, axis=alt.Axis(format="%d %b")), y=alt.Y("count:Q", title=None),
            tooltip=[alt.Tooltip("day:T", format="%a %d %b"), "count"]), width="stretch")
    with b:
        st.subheader("Open backlog by age")
        open_t = t[t["status"].isin(rules.OPEN_STATUSES)]
        age = (pd.Timestamp(rules.now()) - open_t["created_at"]).dt.total_seconds() / 3600
        buckets = pd.cut(age, [0, 4, 24, 72, 1e9], labels=["< 4 h", "4-24 h", "1-3 days", "> 3 days"])
        ages = ["< 4 h", "4-24 h", "1-3 days", "> 3 days"]
        backlog = pd.DataFrame({"age": buckets.astype(str), "priority": open_t["priority"]}).value_counts().reset_index(name="count")
        bar(backlog, "age", "count", colour="priority", order=ages,
            colour_order=[p for p in rules.PRIORITIES if p in set(backlog["priority"])])

    a, b = st.columns(2, gap="large")
    with a:
        st.subheader("Incidents by channel")
        bar(t["channel"].value_counts().reset_index(name="count"), "channel", "count", horizontal=True)
    with b:
        st.subheader("Top configuration items by incidents")
        names = dict(zip(itsm.get_cis()["id"], itsm.get_cis()["name"]))
        top = t["ci_id"].dropna().map(names).value_counts().head(7).reset_index(name="count")
        bar(top, "ci_id", "count", horizontal=True)


def builder():
    st.caption("Build your own report: pick a table, what to group by and how to show it.")
    c1, c2, c3, c4 = st.columns(4)
    source = c1.selectbox("Table", list(itsm.REPORT_SOURCES), key="rb_source")
    fields = itsm.REPORT_SOURCES[source]
    group = c2.selectbox("Group by", fields, key=f"rb_group_{source}")
    stack = c3.selectbox("Stack by", ["(none)"] + [f for f in fields if f != group], key=f"rb_stack_{source}")
    chart = c4.selectbox("Show as", ["Bar", "Horizontal bar", "Table"], key="rb_chart")
    open_only = st.toggle("Only open / active records", key="rb_open")
    show_report(source, group, None if stack == "(none)" else stack, chart, open_only)
    with st.popover("💾 Save this report"):
        name = st.text_input("Report name", key="rb_name")
        if st.button("Save", key="rb_save") and name.strip():
            itsm.save_report(name.strip(), source, group, None if stack == "(none)" else stack, chart, open_only,
                             st.session_state["agent"])
            ui.flash("Report saved")
            st.rerun()


def show_report(source, group, stack, chart, open_only):
    df = itsm.report_data(source)
    if open_only:
        df = df[df["_open"]]
    cols = [group] + ([stack] if stack else [])
    counts = df.groupby(cols).size().reset_index(name="count").sort_values("count", ascending=False)
    if counts.empty:
        st.info("No records match.")
        return
    if chart == "Table":
        table = counts.pivot_table(index=group, columns=stack, values="count", fill_value=0, margins=True,
                                   margins_name="Total") if stack else counts
        st.dataframe(table, width="stretch")
    else:
        bar(counts, group, "count", colour=stack, horizontal=chart == "Horizontal bar",
            height=max(240, 26 * counts[group].nunique()) if chart == "Horizontal bar" else 300)
    st.caption(f"{len(df)} records")


def saved():
    reports = itsm.get_saved_reports()
    if reports.empty:
        st.info("No saved reports yet. Build one in the Report builder tab.")
    for r in reports.itertuples():
        with st.expander(f"📊 {r.name}  ·  {r.source}  ·  by {r.owner}"):
            show_report(r.source, r.group_by, r.stack_by if isinstance(r.stack_by, str) else None, r.chart,
                        bool(r.open_only))
            if st.button("Delete", key=f"del_rep_{r.id}"):
                itsm.delete_report(int(r.id))
                st.rerun()


def render():
    st.title("📈 Reports")
    tab_k, tab_b, tab_s = st.tabs(["Service KPIs", "Report builder", "Saved reports"])
    with tab_k:
        kpis()
    with tab_b:
        builder()
    with tab_s:
        saved()
