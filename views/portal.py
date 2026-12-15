"""
Service Portal: what employees see (like ServiceNow's /sp).

  - search knowledge and the catalog from one box
  - report an issue (creates an incident, after suggesting articles: "knowledge deflection")
  - request something from the service catalog (creates REQ/RITM, approval, tasks)
  - track my incidents and requests, comment, confirm a fix, rate the service
"""

from datetime import date

import pandas as pd
import streamlit as st

import database as db
import helpdesk_rules as rules
import itsm
import ui

HOW_BAD = {"I can't work at all": "High", "I can work, but it's slowing me down": "Medium",
           "It's annoying, but I can work": "Low"}
FRIENDLY_CATEGORY = {"My laptop or phone": "Hardware", "An app or software": "Software", "Email": "Email",
                     "Logging in or access": "Account & access", "Wi-Fi, VPN or internet": "Network",
                     "Printing": "Printer", "A suspicious email or security worry": "Security"}


def go(view, **state):
    st.session_state.update(portal_view=view, **state)


def me():
    return st.session_state["agent"]


@st.dialog("Knowledge article", width="large")
def article_dialog(kb_id):
    itsm.record_view(kb_id)
    a = itsm.get_article(kb_id)
    st.markdown(f"### {a.title}")
    st.caption(f"{itsm.kb_number(a.id)} · {a.category} · updated {a.updated_at:%d %b %Y} · {int(a.views)} views")
    st.markdown(a.body)
    st.divider()
    st.write("Was this helpful?")
    c1, c2, _ = st.columns([1, 1, 3])
    if c1.button("👍 Yes", width="stretch"):
        itsm.rate_article(kb_id, True, me())
        ui.flash("Thanks for the feedback!")
        st.rerun()
    if c2.button("👎 No", width="stretch"):
        itsm.rate_article(kb_id, False, me())
        go("report")
        st.rerun()


# ---------------------------------------------------------------------------
# Home
# ---------------------------------------------------------------------------
def home():
    first = me().split()[0]
    st.markdown(f'<div class="hero"><h2>How can we help, {first}?</h2>'
                f'<p>Search for answers, report an issue or request something.</p></div>', unsafe_allow_html=True)
    query = st.text_input("Search", placeholder="🔍 e.g. reset password, VPN, new laptop…", label_visibility="collapsed",
                          key="portal_search")
    if query.strip():
        arts = itsm.get_articles(published_only=True)
        words = [w for w in query.lower().split() if len(w) > 2]
        hit = lambda text: any(w in text.lower() for w in words)  # noqa: E731
        arts = arts[(arts["title"] + " " + arts["body"]).map(hit)].sort_values("views", ascending=False)
        cat = itsm.get_catalog()
        cat = cat[(cat["name"] + " " + cat["description"]).map(hit)]
        st.markdown(f"**{len(arts)} article(s), {len(cat)} catalog item(s)**")
        for a in arts.head(6).itertuples():
            if st.button(f"📘 {a.title}", key=f"ps_kb_{a.id}", type="tertiary"):
                article_dialog(a.id)
        for c in cat.itertuples():
            st.button(f"{c.icon} Request: {c.name}", key=f"ps_cat_{c.id}", type="tertiary", on_click=go,
                      args=("item",), kwargs={"portal_item": int(c.id)})
        st.button("😕 Didn't find it? Report an issue", type="tertiary", on_click=go, args=("report",))
        st.divider()

    tiles = [("🛠️", "Report an issue", "Something broken or not working?", "report"),
             ("🛒", "Request something", "Hardware, software and access", "catalog"),
             ("📘", "Knowledge base", "How-tos and fixes", "kb"),
             ("📥", "My requests", "Track what you've asked for", "mine")]
    cols = st.columns(4)
    for col, (icon, title, text, view) in zip(cols, tiles):
        with col.container(border=True):
            st.markdown(f"### {icon}\n**{title}**  \n:gray[{text}]")
            st.button("Open →", key=f"tile_{view}", on_click=go, args=(view,), type="tertiary")

    st.subheader("Your open items")
    items = my_items()
    open_items = items[items["open"]]
    if open_items.empty:
        st.caption("Nothing open. 🎉")
    for r in open_items.head(6).itertuples():
        st.button(f"{r.number} · {r.title} — {r.state}", key=f"home_{r.kind}_{r.id}", type="tertiary",
                  on_click=go, args=("item_detail",), kwargs={"portal_record": (r.kind, int(r.id))})

    st.subheader("Popular articles")
    pop = itsm.get_articles(published_only=True).sort_values("views", ascending=False).head(5)
    for a in pop.itertuples():
        if st.button(f"📘 {a.title}  :gray[· {int(a.views)} views]", key=f"pop_{a.id}", type="tertiary"):
            article_dialog(a.id)


# ---------------------------------------------------------------------------
# Report an issue
# ---------------------------------------------------------------------------
def report():
    st.button("← Portal home", type="tertiary", on_click=go, args=("home",))
    st.title("🛠️ Report an issue")
    title = st.text_input("What's wrong? *", placeholder="e.g. Outlook isn't getting new emails")
    sugg = itsm.suggest_articles(title)
    if not sugg.empty:
        with st.container(border=True):
            st.markdown("💡 **These articles might fix it straight away:**")
            for a in sugg.itertuples():
                if st.button(f"📘 {a.title}", key=f"rep_kb_{a.id}", type="tertiary"):
                    article_dialog(a.id)
    details = st.text_area("Tell us more", placeholder="When did it start? Any error message?")
    c1, c2 = st.columns(2)
    area = c1.selectbox("What's it about?", list(FRIENDLY_CATEGORY))
    how = c2.radio("How is it affecting you?", list(HOW_BAD))
    others = st.checkbox("Other people in my team have the same problem")
    if st.button("Submit", type="primary"):
        if not title.strip():
            st.error("Tell us what's wrong.")
            return
        tid = db.add_ticket(title.strip(), details.strip(), me(), FRIENDLY_CATEGORY[area],
                            "Medium" if others else "Low", HOW_BAD[how], actor=me(), channel="Self-service portal")
        ui.flash(f"Thanks! {db.ticket_number(tid)} has been logged.")
        go("item_detail", portal_record=("ticket", tid))
        st.rerun()


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------
def catalog():
    st.button("← Portal home", type="tertiary", on_click=go, args=("home",))
    st.title("🛒 Request something")
    cat = itsm.get_catalog()
    pick = st.segmented_control("Category", ["All"] + rules.CATALOG_CATEGORIES, default="All", key="cat_filter",
                                label_visibility="collapsed") or "All"
    if pick != "All":
        cat = cat[cat["category"] == pick]
    cols = st.columns(3)
    for i, c in enumerate(cat.itertuples()):
        with cols[i % 3].container(border=True):
            st.markdown(f"### {c.icon}\n**{c.name}**  \n:gray[{c.description}]")
            st.caption(("$" + f"{c.price:,.0f}" if c.price else "Free") + f" · {c.delivery_days} day(s)"
                       + (" · needs manager approval" if c.needs_approval else ""))
            st.button("Order", key=f"order_{c.id}", on_click=go, args=("item",), kwargs={"portal_item": int(c.id)},
                      type="primary", width="stretch")


def order_item():
    st.button("← Back to catalog", type="tertiary", on_click=go, args=("catalog",))
    cat = itsm.get_catalog().set_index("id")
    item_id = st.session_state.get("portal_item")
    if item_id not in cat.index:
        go("catalog")
        st.rerun()
    item = cat.loc[item_id]
    st.title(f"{item.icon} {item['name']}")
    st.caption(item.description)
    person = db.get_person(me())
    team = db.get_staff()
    can_order_for = [me()] + (team[team["manager"] == me()]["name"].tolist() if person is not None else [])
    if "itil" in rules.roles_for(me()):
        can_order_for = [me()] + [n for n in team["name"] if n != me()]
    requested_for = st.selectbox("Requested for", can_order_for,
                                 help="Managers and IT staff can order for other people.")
    answers = {}
    for label, kind, options in item.variables:
        key = f"var_{item_id}_{label}"
        if kind == "select":
            answers[label] = st.selectbox(label, options, key=key)
        elif kind == "checkbox":
            answers[label] = st.checkbox(label, key=key)
        elif kind == "date":
            answers[label] = str(st.date_input(label, value=date.today(), key=key))
        else:
            answers[label] = st.text_input(label, key=key)
    rf = db.get_person(requested_for)
    if item.needs_approval:
        mgr = None if rf is None else rf["manager"]
        st.info(f"🗳️ This needs approval from **{mgr or 'no one (no manager on file)'}**."
                if mgr and mgr != me() else "🗳️ Approval skipped because you are the manager.")
    st.markdown(f"**Total: {'$' + format(item.price, ',.0f') if item.price else 'Free'}** · "
                f"delivery in about {item.delivery_days} day(s)")
    if st.button("Submit order", type="primary"):
        _, ritm = itsm.submit_request(int(item_id), requested_for, me(), answers)
        ui.flash(f"Ordered! {rules.number('ritm', ritm)}")
        go("item_detail", portal_record=("ritm", ritm))
        st.rerun()


# ---------------------------------------------------------------------------
# Knowledge
# ---------------------------------------------------------------------------
def kb():
    st.button("← Portal home", type="tertiary", on_click=go, args=("home",))
    st.title("📘 Knowledge base")
    arts = itsm.get_articles(published_only=True)
    q = st.text_input("Search articles", placeholder="🔍 Search…", label_visibility="collapsed", key="pkb_q")
    pick = st.segmented_control("Category", ["All"] + rules.KB_CATEGORIES, default="All", key="pkb_cat",
                                label_visibility="collapsed") or "All"
    if pick != "All":
        arts = arts[arts["category"] == pick]
    if q:
        arts = arts[(arts["title"] + " " + arts["body"]).str.contains(q, case=False, regex=False)]
    for a in arts.sort_values("views", ascending=False).itertuples():
        with st.container(border=True):
            x, y = st.columns([5, 1], vertical_alignment="center")
            x.markdown(f"**{a.title}**  \n:gray[{a.category} · {int(a.views)} views · 👍 {int(a.helpful_yes)}]")
            if y.button("Read", key=f"pkb_{a.id}", width="stretch"):
                article_dialog(a.id)


# ---------------------------------------------------------------------------
# My requests
# ---------------------------------------------------------------------------
def my_items():
    t = db.get_tickets()
    t = t[t["requester"] == me()]
    r = itsm.get_ritms()
    r = r[(r["requested_for"] == me()) | (r["opened_by"] == me())]
    rows = [{"kind": "ticket", "id": x.id, "number": db.ticket_number(x.id), "title": x.title,
             "state": x.status, "updated": x.updated_at, "open": x.status in rules.OPEN_STATUSES + ["Resolved"]}
            for x in t.itertuples()]
    rows += [{"kind": "ritm", "id": x.id, "number": rules.number("ritm", x.id), "title": f"{x.icon} {x.item_name}"
              + ("" if x.requested_for == me() else f" for {x.requested_for}"), "state": x.state,
              "updated": x.updated_at, "open": x.state in rules.RITM_OPEN} for x in r.itertuples()]
    df = pd.DataFrame(rows, columns=["kind", "id", "number", "title", "state", "updated", "open"])
    return df.sort_values("updated", ascending=False)


def mine():
    st.button("← Portal home", type="tertiary", on_click=go, args=("home",))
    st.title("📥 My requests")
    items = my_items()
    view = st.segmented_control("Show", ["Open", "All"], default="Open", key="mine_view",
                                label_visibility="collapsed") or "Open"
    shown = items[items["open"]] if view == "Open" else items
    ui.clickable_table(pd.DataFrame({"Number": shown["number"], "What": shown["title"], "State": shown["state"],
                                     "Last update": shown["updated"].map(ui.time_ago)}),
                       list(zip(shown["kind"], shown["id"])),
                       lambda rec: go("item_detail", portal_record=(rec[0], int(rec[1]))),
                       key="tbl_mine", height=ui.table_height(len(shown)))


def add_comment(tid, key):
    text = st.session_state[key].strip()
    if text:
        db.add_ticket_note(tid, me(), text, kind="comment")
        st.session_state[key] = ""
        ui.flash("Comment sent to IT")


def confirm_fixed(tid, fixed):
    if fixed:
        db.update_ticket(tid, me(), status="Closed")
        ui.flash("Thanks for confirming!")
    else:
        db.add_ticket_note(tid, me(), "Still not working, reopened by caller.", kind="comment")
        db.update_ticket(tid, me(), status="In Progress")
        ui.flash("Reopened. IT has been told.")


def rate(tid, key):
    score = st.session_state[key]
    if score is not None:
        db.set_csat(tid, score + 1, me())
        ui.flash("Thanks for rating us!", "⭐")


def cancel_request(rid):
    itsm.cancel_ritm(rid, me())
    ui.flash("Request cancelled")


def item_detail():
    kind, rid = st.session_state.get("portal_record", ("", 0))
    st.button("← My requests", type="tertiary", on_click=go, args=("mine",))
    if kind == "ticket":
        t = db.tickets_with_sla()
        t = t[t["id"] == rid].iloc[0]
        st.title(f"{db.ticket_number(rid)} · {t.title}")
        st.markdown(f"{ui.status_badge(t.status)} :gray[logged {ui.time_ago(t.created_at)} · "
                    f"{t.assignment_group} team is on it" + (f" ({t.assigned_to})" if t.assigned_to != "Unassigned" else "") + "]")
        ui.stage_bar(["New", "In Progress", "Resolved", "Closed"], "In Progress" if t.status == "On Hold" else t.status)
        if t.status == "Resolved":
            st.success("IT thinks this is fixed. Is it?")
            a, b, _ = st.columns([1, 1, 3])
            a.button("👍 Yes, close it", on_click=confirm_fixed, args=(rid, True), type="primary", width="stretch")
            b.button("👎 No, still broken", on_click=confirm_fixed, args=(rid, False), width="stretch")
        if t.status in rules.DONE_STATUSES and pd.isna(t.csat):
            st.write("How did we do?")
            key = f"csat_{rid}"
            st.feedback("stars", key=key, on_change=rate, args=(rid, key))
        if t.status in rules.OPEN_STATUSES:
            key = f"pc_{rid}"
            st.text_area("Add a comment", key=key, placeholder="Anything else IT should know?")
            st.button("Send", on_click=add_comment, args=(rid, key))
        st.subheader("Updates")
        ui.timeline(db.get_activity("ticket", rid), customer_view=True)
    elif kind == "ritm":
        r = itsm.get_ritm(rid)
        st.title(f"{rules.number('ritm', rid)} · {r.icon} {r.item_name}")
        st.markdown(f"{ui.state_badge(r.state)} :gray[for {r.requested_for} · ordered {ui.time_ago(r.created_at)} · "
                    f"expected by {r.due_at:%a %d %b}]")
        flow = ["Waiting for approval", "Fulfilment", "Completed"] if r.needs_approval else ["Fulfilment", "Completed"]
        ui.stage_bar(flow + ([r.state] if r.state in ("Rejected", "Cancelled") else []), r.state)
        for a in itsm.get_approvals("ritm", rid).itertuples():
            st.markdown(f"🗳️ Approval from **{a.approver}**: {ui.state_badge(a.state)}"
                        + (f" :gray[“{a.comments}”]" if a.comments else ""))
        st.dataframe(pd.DataFrame({"Question": list(r.answers), "Answer": [str(v) for v in r.answers.values()]}),
                     hide_index=True)
        if r.state in rules.RITM_OPEN:
            st.button("Cancel this request", on_click=cancel_request, args=(rid,))
        st.subheader("Updates")
        act = db.get_activity("ritm", rid)
        ui.timeline(act[act["kind"].isin(["created", "status", "approval", "completed"])])


def render():
    st.session_state.setdefault("portal_view", "home")
    {"home": home, "report": report, "catalog": catalog, "item": order_item, "kb": kb, "mine": mine,
     "item_detail": item_detail}.get(st.session_state["portal_view"], home)()
