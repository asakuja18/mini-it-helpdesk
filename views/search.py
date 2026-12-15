"""Global search across every module (the search box at the top of the sidebar)."""

import streamlit as st

import itsm
import ui

KIND_LABELS = {"incident": "🎫 Incidents", "problem": "🔍 Problems", "change": "🔁 Changes", "ritm": "📦 Requests",
               "kb": "📘 Knowledge", "ci": "🧩 Configuration items", "asset": "💻 Assets", "person": "👤 People"}


def render():
    query = st.session_state.get("global_search", "")
    st.title("🔎 Search")
    if not query.strip():
        st.info("Type in the search box in the sidebar. A record number like INC0010049 or CHG0010002 opens it directly.")
        return
    hits = itsm.search(query)
    st.caption(f"**{len(hits)}** results for “{query}”")
    for kind, label in KIND_LABELS.items():
        rows = hits[hits["kind"] == kind]
        if rows.empty:
            continue
        st.subheader(f"{label} ({len(rows)})")
        for r in rows.head(15).itertuples():
            prefix = f"{r.number} · " if r.number and r.kind != "person" else ""
            st.button(f"{prefix}{r.title}  :gray[· {r.state}]", key=f"hit_{kind}_{r.id}", type="tertiary",
                      on_click=ui.open_record, args=(kind, r.id))
