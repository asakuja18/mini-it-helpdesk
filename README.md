# 🛠️ Mini IT Helpdesk & Asset Tracker

A small IT service desk web app built with **Python, Streamlit and SQLite**.
It shows the everyday work of an IT support / service desk team: logging and prioritising
tickets, tracking SLAs, managing IT assets, and running onboarding and offboarding.

**Live demo:** _add your Streamlit link here_
All data is fake and is reloaded each time the app starts. Feel free to click around and change things.

---

## Features

| Area | What it does |
|---|---|
| **Tickets** | Create, assign and update tickets (New → In Progress → Waiting → Resolved). Priority **P1–P4** is calculated from **impact × urgency** (priority matrix). Each priority has a target resolution time, and tickets are flagged 🟢 On track, 🟠 At risk, 🔴 Breached or ✅ Met. |
| **Asset register** | Laptops, phones and software licences, with asset tag, holder, status (In use / In stock / Repair / Retired), purchase date and age. Includes a data-quality rule: "In use" assets must have an owner, and other statuses must not. |
| **On/offboarding** | Adding a new starter creates an IT checklist (accounts, MFA, equipment, access, welcome). Adding a leaver creates an offboarding checklist **plus a "Collect …" task for every asset they hold**. Ticking that task returns the asset to stock automatically. |
| **Dashboard** | KPIs (open tickets, breached SLAs, open P1s, SLA % met, active checklists), charts by priority, status, technician and asset status, plus a list of breached tickets. |

### Priority matrix and SLA targets

| Impact ↓ / Urgency → | High | Medium | Low |
|---|---|---|---|
| **High** | P1 | P2 | P3 |
| **Medium** | P2 | P3 | P4 |
| **Low** | P3 | P4 | P4 |

| Priority | Target resolution |
|---|---|
| P1 | 4 hours |
| P2 | 8 hours |
| P3 | 24 hours |
| P4 | 72 hours |

A ticket is **At risk** when less than 25% of its allowed time is left.

---

## How the code is organised

```
app.py              Screens (Streamlit): sidebar menu + 4 pages
helpdesk_rules.py   Business rules: priority matrix, SLA targets, checklist templates
database.py         All SQL: create tables, read and write data
sample_data.py      Fake demo data, loaded automatically at start-up
requirements.txt    Python packages for Streamlit Cloud to install
```

Each file has one job (**separation of concerns**):

- **Rules** don't know about screens or SQL, so a policy change (e.g. P2 = 6 hours) is a one-line edit.
- **Database** functions use `?` placeholders (**parameterised queries**), which prevent SQL injection.
- **Screens** only call functions. They never write SQL directly.

### Database design (5 tables)

- `staff`: people who raise tickets and hold assets
- `tickets`: one row per ticket. Priority is **stored** when the ticket is created. SLA status is **calculated** each time, so it is always current.
- `assets`: one row per laptop, phone or licence, with a unique asset tag (LAP-0001, PHN-0001, LIC-0001)
- `checklists`: one row per starter or leaver
- `checklist_tasks`: many tasks per checklist (a **one-to-many** relationship using a foreign key). Return tasks also link to `assets`.

### Why the sample data reloads

Streamlit Community Cloud is free, but its storage is temporary: the SQLite file can be
wiped when the app restarts or wakes from sleep. So at start-up the app creates the tables
and, if they're empty, loads fake data. Ticket times are set **relative to now**, so every
visitor sees a realistic mix of on-track, at-risk and breached tickets.
A **Reset demo data** button in the sidebar restores the original data at any time.

---

## Run it on your computer

```bash
git clone https://github.com/<your-username>/mini-it-helpdesk.git
cd mini-it-helpdesk
python -m venv .venv
# Windows: .venv\Scripts\activate     Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Deploy for free (Streamlit Community Cloud)

1. Push this folder to a **public** GitHub repo.
2. Go to share.streamlit.io and sign in with GitHub.
3. Click **Create app**, then choose the repo and branch, and set the main file to `app.py`.
4. Optional: choose a custom subdomain, e.g. `ankit-it-helpdesk`.
5. Click **Deploy**. Then add the link to the top of this README, your resume and LinkedIn.

---

## Limitations and what I would add next

- SLA clock uses calendar hours. A real service desk would use business hours and pause the clock while a ticket is **Waiting** on the customer.
- No login or roles (agent vs. requester). A real system would need authentication.
- Ticket history and comments (an audit trail of who changed what, and when)
- Email notification when a P1 is logged or an SLA is about to breach
- SQLite is fine for a demo but not for many users at once. In production I'd use PostgreSQL or an ITSM tool such as ServiceNow, Jira Service Management or Freshservice.
