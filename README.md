# 🛠️ IT Support Desk: Mini ITSM System

A working IT service desk built with **Python, Streamlit and SQLite**, modelled on how tools
like ServiceNow and Freshservice work. It covers incident management with SLA tracking,
an IT asset register, a staff directory, and onboarding/offboarding, all linked together
and fully clickable.

**🔗 Live demo:** https://ankit-it-supportdesk.streamlit.app
The demo uses fake data that reloads when the app restarts. You can click anything, create
tickets, assign laptops and tick checklists.

---

## What you can do

| Area | Features |
|---|---|
| **Dashboard** | KPI cards (open, breached, at risk, my queue, SLA % met, onboarding). A "Needs attention" list. Clickable charts by priority, status, technician and asset status. A 7-day created vs resolved trend. A live activity feed. **Every number, bar and row opens the matching records.** |
| **Tickets** | Queue views (All open, Assigned to me, Unassigned, Breached, Resolved), search and filters. Priority **P1–P4 is calculated from impact × urgency** (ITIL priority matrix). SLA targets, time left and % of SLA used. Ticket pages have quick actions (Assign to me, Start work, Waiting, **Resolve with a required resolution note**, Reopen), work notes and a full history. The side panel shows the requester, their devices and their other tickets. |
| **Assets** | Register of laptops, phones and licences, with tag, serial, holder, status, age and warranty. Actions follow the asset's lifecycle: assign, reassign, return to stock, repair, retire, restore. Every change is logged. Hardware over 4 years old is flagged for replacement. |
| **People** | Staff directory with device and open-ticket counts. Profiles show devices, tickets and checklists, with "Log a ticket" and "Start offboarding" buttons. |
| **On/offboarding** | **New starter** adds the person and creates an onboarding checklist, and can issue a spare laptop from stock. **Leaver** creates an offboarding checklist with a **"Collect …" task for every asset they hold**. Ticking a collect task returns that asset to stock, and finishing the checklist marks the person as left. |
| **Signed in as** | Pick any technician in the sidebar. "Assigned to me" and every logged action use that name. |

### Priority matrix and SLA targets

| Impact ↓ / Urgency → | High | Medium | Low |
|---|---|---|---|
| **High** (whole company / key system) | P1 | P2 | P3 |
| **Medium** (a team) | P2 | P3 | P4 |
| **Low** (one person) | P3 | P4 | P4 |

| Priority | P1 | P2 | P3 | P4 |
|---|---|---|---|---|
| Target resolution | 4 h | 8 h | 24 h | 72 h |

**At risk** means less than 25% of the allowed time is left. **Breached** means past the due time.

---

## How the code is organised

```
app.py               Start-up, sidebar and page navigation
helpdesk_rules.py    Business rules: priority matrix, SLA targets, checklist templates, colours
database.py          All SQL: tables, reads, writes, and the activity log (audit trail)
sample_data.py       Realistic fake data with history, loaded at start-up
ui.py                Shared building blocks: badges, clickable tables and charts, timeline, navigation
views/
  dashboard.py       Dashboard page
  tickets.py         Ticket queue, ticket page, New ticket and Resolve pop-ups
  assets.py          Asset register, asset page, Add asset pop-up
  people.py          Staff directory and profiles
  onboarding.py      Checklists, New starter and Leaver pop-ups
.streamlit/config.toml   Colour theme
```

**Design decisions**

- **Separation of concerns:** business rules, data access and screens are kept apart. A policy change (e.g. P2 = 6 hours) is a one-line edit in `helpdesk_rules.py`.
- **Audit trail:** every change writes a row to an `activity` table (who, when, what changed, e.g. "Status: Waiting → Resolved"). That's where the ticket and asset history and the dashboard feed come from.
- **Calculated, not stored:** SLA status and time left are worked out each time from the created time and priority, so they're always up to date.
- **Connected processes:** offboarding updates the asset register and the staff directory automatically, so equipment can't be "lost" when someone leaves.
- **Safe SQL:** parameterised queries (`?` placeholders) prevent SQL injection.
- **6 tables:** `staff`, `tickets`, `assets`, `checklists`, `checklist_tasks` (one-to-many), `activity`.

### Why the demo data reloads
Streamlit Community Cloud is free, but its storage is temporary. On start-up the app creates
the tables and loads fake data if they're empty. All times are set relative to *now*, so
every visitor sees a realistic mix of on-track, at-risk and breached tickets.

---

## Run it on your computer

```bash
git clone https://github.com/asakuja18/mini-it-helpdesk.git
cd mini-it-helpdesk
python -m venv .venv
# Windows: .venv\Scripts\activate     Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Limitations and what I'd add next
- The SLA clock uses calendar hours. A real desk would use business hours and pause the clock while a ticket is *Waiting* on the user.
- There's no real login or roles; "Signed in as" is simulated. A real system would use SSO (e.g. Microsoft Entra ID).
- Email notifications for P1s and SLA warnings
- A self-service portal for staff to log their own tickets, plus a knowledge base
- PostgreSQL instead of SQLite for many simultaneous users
