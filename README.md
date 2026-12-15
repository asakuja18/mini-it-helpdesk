# Contoso IT Services: a ServiceNow-style ITSM app

**Live demo:** https://ankit-it-supportdesk.streamlit.app

This is a working IT service management (ITSM) system for a fictional Perth company, Contoso Pty Ltd. It follows the ITIL processes and the record structure that ServiceNow uses: incident, major incident, problem, change, service catalog requests, knowledge, CMDB, approvals and SLAs. It's built with Python, Streamlit and SQLite, and runs on fake data.

> It is **ServiceNow-style**, not a copy of ServiceNow. It shows how these processes work and connect, built from scratch.

## Try it in 5 minutes

Use **Signed in as** in the sidebar to switch between personas, so you can see the system the way each role sees it.

| Persona | Role | What to try |
|---|---|---|
| Ankit Sakuja | admin + IT agent | Agent home → open the **Xero major incident** → see the change that caused it |
| Mei Chen | IT agent, major incident manager | **Major incidents** → accept the warehouse scanner P1 → send a stakeholder update |
| Zara Ahmed | Change manager (CAB) | **My approvals** → approve the VPN firmware change |
| James Taylor | Finance manager | **My approvals** → approve Olivia's Power BI licence |
| Olivia Brown | Employee | **Service Portal** → type "VPN" and see the suggested articles → order a laptop → track it |

## Modules

| Module | ServiceNow equivalent | What it does |
|---|---|---|
| Service Portal | Service Portal (/sp) | Employees search knowledge, report issues, order from the catalog, track requests, rate the service |
| Incidents | Incident | Caller, category, CI, assignment group, impact × urgency = priority, response + resolution SLAs, on-hold reasons, resolution codes, work notes vs comments to the caller, parent/child incidents |
| Major incidents | Major Incident Management | Every P1 is proposed automatically; accept, bridge call, response playbook, timed stakeholder updates, child incidents, affected services from the CMDB, post-incident review |
| Problems | Problem | Root cause, workaround, known errors, linked incidents, publish a known error article, raise the fix as a change; resolving a problem resolves its incidents |
| Changes | Change | Normal / Standard / Emergency state models, risk questionnaire, CAB and ECAB approvals, conflict detection (same CI, change freezes), change calendar, standard change catalog, close codes |
| Requests | Request / RITM / SCTASK | Catalog orders with variables, manager approval, fulfilment tasks run in order, delivery dates; hardware and licences become assets when the request is completed |
| My approvals | Approvals (sysapproval_approver) | Approve or reject with comments; admins can act on behalf of an approver |
| Knowledge | Knowledge Management | Draft → Review → Published → Retired, views, helpful ratings, articles created from incidents and problems, suggested articles as users type |
| CMDB | CMDB + Dependency Views | Configuration items and their relationships, dependency map, impact analysis ("what breaks if this goes down?") |
| Assets, People, On/offboarding | Hardware/Software Asset Mgmt, HR Service Delivery (simplified) | Asset register, staff directory, joiner and leaver checklists |
| Reports | Reports / Performance Analytics | MTTR, SLA compliance, CSAT, change success, backlog age, plus a report builder with saved reports |
| Admin console | System administration | Users and roles, assignment groups, SLA definitions (editable), assignment rules, catalog item designer, email outbox, scheduled jobs, system log |
| Search, notifications | Global search, notifications | Search everything or type a number (INC0010056) to jump to it; a bell icon for each user's notifications |

## Business rules (what happens automatically)

- **Assignment rule:** an incident's category picks the assignment group (Network → Network team).
- **Priority:** worked out from impact × urgency, never typed in. A P1 is proposed as a major incident.
- **SLAs:** response and resolution targets per priority. Status is Met, On track, At risk (under 25% of the time left) or Breached.
- **Changing the assignment group** adds 1 to the reassignment count and clears the assignee if they aren't in the new group.
- **Resolving a parent incident** resolves its child incidents. **Resolving a problem** resolves the incidents linked to it.
- **Change Authorize** sends approval requests to the CAB (or the ECAB for emergencies). When everyone approves, the change moves to Scheduled. One rejection cancels it.
- **Catalog workflow:** manager approval first, then the fulfilment tasks one at a time. When the last task closes, the request is completed, the order is closed and an asset is created.
- **Scheduled jobs:**
  - resolved incidents close automatically after 3 days;
  - an SLA breach check emails the manager of each group with a breached incident.
- **Notifications:** key events write an email to the outbox, and it shows in that person's bell.

## How it's built

```
app.py             start-up, personas and roles, the menu, sidebar
helpdesk_rules.py  business rules as configuration (priority matrix, SLAs, state models, catalog, groups)
database.py        tables, incidents, major incidents, assets, checklists, activity log, notifications
itsm.py            problem, change, approvals, catalog/requests, knowledge, CMDB, search, report data
sample_data.py     linked fake data, all timed relative to "now"
ui.py              shared look and behaviour (badges, clickable tables and charts, timelines)
views/             one file per page
```

- **Database:** SQLite, 24 tables. All SQL uses parameters (`?`), which stops SQL injection.
- **Audit trail:** every change is written to an activity table, so each record has a full history.
- **Fake data:** loaded on start-up, because free hosting can wipe the database file.

## Run it locally

```bash
pip install -r requirements.txt
streamlit run app.py
```
