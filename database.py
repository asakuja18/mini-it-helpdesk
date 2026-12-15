"""
database.py
-----------
Every piece of code that reads from or writes to the SQLite database lives here
(the ITSM modules - problem, change, requests, knowledge, CMDB - are in itsm.py).
The screens never write SQL themselves - they call these functions.

SQLite = a whole database stored in one file (helpdesk.db). No server needed.

Every change is also written to the 'activity' table, giving each record a full
history (an "audit trail", like ServiceNow's sys_audit / activity stream), and
important events write a message to the 'notifications' table (like sys_email).
"""

import sqlite3
from contextlib import closing
from datetime import timedelta

import pandas as pd

import helpdesk_rules as rules

DB_PATH = "helpdesk.db"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
SCHEMA_VERSION = 3


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def run_query(sql, params=()):
    """Run a SELECT and return the result as a pandas DataFrame (a table)."""
    with closing(get_connection()) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def run_action(sql, params=()):
    """Run an INSERT / UPDATE / DELETE, save it, and return the new row's id."""
    with closing(get_connection()) as conn:
        with conn:
            return conn.execute(sql, params).lastrowid


def to_text(dt):
    if dt is None or (not isinstance(dt, str) and pd.isna(dt)):
        return None
    return dt if isinstance(dt, str) else dt.strftime(TIME_FORMAT)


def clean(row):
    """Turn missing values (NaN) in one record into None, so `if row.field:` works as expected."""
    return None if row is None else row.astype(object).where(row.notna(), None)


def dates(df, *cols):
    for col in cols:
        if col in df:
            df[col] = pd.to_datetime(df[col])
    return df


# ---------------------------------------------------------------------------
# Tables. The '?' marks in SQL are placeholders: values are passed separately,
# which protects against SQL injection.
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE, department TEXT NOT NULL, job_title TEXT, email TEXT,
    manager TEXT, location TEXT, active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS assignment_groups (
    name TEXT PRIMARY KEY, manager TEXT NOT NULL, description TEXT
);
CREATE TABLE IF NOT EXISTS group_members (
    group_name TEXT NOT NULL REFERENCES assignment_groups(name), member TEXT NOT NULL,
    PRIMARY KEY (group_name, member)
);

CREATE TABLE IF NOT EXISTS sla_definitions (
    priority TEXT PRIMARY KEY, response_minutes INTEGER NOT NULL, resolution_hours REAL NOT NULL
);

-- Incidents (table kept as 'tickets' from version 1 of the app)
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, description TEXT, requester TEXT NOT NULL, category TEXT NOT NULL,
    impact TEXT NOT NULL, urgency TEXT NOT NULL, priority TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'New',
    assignment_group TEXT NOT NULL DEFAULT 'Service Desk',
    assigned_to TEXT NOT NULL DEFAULT 'Unassigned',
    channel TEXT NOT NULL DEFAULT 'Phone',
    hold_reason TEXT, close_code TEXT,
    ci_id INTEGER, problem_id INTEGER, change_id INTEGER, parent_id INTEGER, kb_id INTEGER,
    major_state TEXT NOT NULL DEFAULT '',
    reassign_count INTEGER NOT NULL DEFAULT 0,
    csat INTEGER,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    first_response_at TEXT, resolved_at TEXT, closed_at TEXT
);

CREATE TABLE IF NOT EXISTS major_incidents (
    ticket_id INTEGER PRIMARY KEY, manager TEXT, bridge TEXT, business_impact TEXT,
    accepted_at TEXT, next_update_at TEXT,
    pir_summary TEXT, pir_root_cause TEXT, pir_actions TEXT, pir_lessons TEXT, pir_done_at TEXT
);
CREATE TABLE IF NOT EXISTS major_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL, step TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, asset_tag TEXT NOT NULL UNIQUE, asset_type TEXT NOT NULL,
    model TEXT NOT NULL, serial_number TEXT, assigned_to TEXT, status TEXT NOT NULL, purchase_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checklists (
    id INTEGER PRIMARY KEY AUTOINCREMENT, person_name TEXT NOT NULL, process TEXT NOT NULL,
    department TEXT, key_date TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checklist_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    checklist_id INTEGER NOT NULL REFERENCES checklists(id) ON DELETE CASCADE,
    area TEXT NOT NULL, task TEXT NOT NULL, asset_id INTEGER REFERENCES assets(id),
    done INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS problems (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT,
    state TEXT NOT NULL DEFAULT 'New', priority TEXT NOT NULL,
    assignment_group TEXT NOT NULL, assigned_to TEXT NOT NULL DEFAULT 'Unassigned', ci_id INTEGER,
    known_error INTEGER NOT NULL DEFAULT 0, workaround TEXT, root_cause TEXT, fix_notes TEXT,
    change_id INTEGER, kb_id INTEGER,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT,
    change_type TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'New', risk TEXT NOT NULL DEFAULT 'Low',
    risk_score INTEGER NOT NULL DEFAULT 0, impact TEXT NOT NULL DEFAULT 'Low',
    assignment_group TEXT NOT NULL, assigned_to TEXT NOT NULL DEFAULT 'Unassigned',
    requested_by TEXT NOT NULL, ci_id INTEGER, problem_id INTEGER,
    planned_start TEXT, planned_end TEXT, actual_start TEXT, actual_end TEXT,
    justification TEXT, implementation_plan TEXT, backout_plan TEXT, test_plan TEXT,
    close_code TEXT, close_notes TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, entity_id INTEGER NOT NULL,
    approver TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'Requested', comments TEXT,
    created_at TEXT NOT NULL, decided_at TEXT
);

CREATE TABLE IF NOT EXISTS catalog_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
    icon TEXT, description TEXT, price REAL NOT NULL DEFAULT 0, delivery_days INTEGER NOT NULL DEFAULT 1,
    needs_approval INTEGER NOT NULL DEFAULT 0, variables TEXT NOT NULL, tasks TEXT NOT NULL,
    creates_asset TEXT, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, requested_for TEXT NOT NULL, opened_by TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'Open', created_at TEXT NOT NULL, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS request_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, request_id INTEGER NOT NULL REFERENCES requests(id),
    item_id INTEGER NOT NULL REFERENCES catalog_items(id), answers TEXT NOT NULL,
    state TEXT NOT NULL, price REAL NOT NULL DEFAULT 0, due_at TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, closed_at TEXT, asset_id INTEGER
);
CREATE TABLE IF NOT EXISTS catalog_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ritm_id INTEGER NOT NULL REFERENCES request_items(id),
    step INTEGER NOT NULL, title TEXT NOT NULL, assignment_group TEXT NOT NULL,
    assigned_to TEXT NOT NULL DEFAULT 'Unassigned', state TEXT NOT NULL DEFAULT 'Open',
    created_at TEXT NOT NULL, closed_at TEXT
);

CREATE TABLE IF NOT EXISTS kb_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, category TEXT NOT NULL,
    body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'Draft', author TEXT NOT NULL,
    ci_id INTEGER, views INTEGER NOT NULL DEFAULT 0, helpful_yes INTEGER NOT NULL DEFAULT 0,
    helpful_no INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cis (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, ci_class TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Operational', environment TEXT NOT NULL DEFAULT 'Production',
    criticality TEXT NOT NULL DEFAULT 'Medium', support_group TEXT NOT NULL, owner TEXT,
    description TEXT, ip_address TEXT, os TEXT, location TEXT
);
CREATE TABLE IF NOT EXISTS ci_relationships (
    id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER NOT NULL REFERENCES cis(id),
    child_id INTEGER NOT NULL REFERENCES cis(id), rel_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, source TEXT NOT NULL,
    group_by TEXT NOT NULL, stack_by TEXT, chart TEXT NOT NULL, open_only INTEGER NOT NULL DEFAULT 0,
    owner TEXT NOT NULL, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, entity_id TEXT NOT NULL,
    at TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, recipient TEXT NOT NULL,
    subject TEXT NOT NULL, body TEXT, entity TEXT, entity_id INTEGER, is_read INTEGER NOT NULL DEFAULT 0
);
"""

ALL_TABLES = ["notifications", "activity", "saved_reports", "ci_relationships", "cis", "kb_articles",
              "catalog_tasks", "request_items", "requests", "catalog_items", "approvals", "changes",
              "problems", "checklist_tasks", "checklists", "assets", "major_tasks", "major_incidents",
              "tickets", "sla_definitions", "group_members", "assignment_groups", "staff", "meta"]


def create_tables():
    with closing(get_connection()) as conn:
        conn.executescript(SCHEMA)
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        conn.commit()


def drop_tables():
    with closing(get_connection()) as conn:
        conn.executescript("PRAGMA foreign_keys = OFF;" + "".join(f"DROP TABLE IF EXISTS {t};" for t in ALL_TABLES))


def schema_is_current():
    try:
        return run_query("SELECT value FROM meta WHERE key = 'schema_version'")["value"][0] == str(SCHEMA_VERSION)
    except Exception:
        return False


def is_empty():
    return run_query("SELECT COUNT(*) AS n FROM tickets")["n"][0] == 0


# ---------------------------------------------------------------------------
# Activity log and notifications
# ---------------------------------------------------------------------------
def log_activity(entity, entity_id, actor, kind, message, at=None):
    run_action("INSERT INTO activity (entity, entity_id, at, actor, kind, message) VALUES (?, ?, ?, ?, ?, ?)",
               (entity, str(entity_id), to_text(at or rules.now()), actor, kind, message))


def get_activity(entity, entity_id):
    df = run_query("SELECT * FROM activity WHERE entity = ? AND entity_id = ? ORDER BY at DESC, id DESC",
                   (entity, str(entity_id)))
    return dates(df, "at")


def get_recent_activity(limit=10, entity=None):
    sql = "SELECT * FROM activity" + (" WHERE entity = ?" if entity else "") + " ORDER BY at DESC, id DESC LIMIT ?"
    return dates(run_query(sql, ((entity,) if entity else ()) + (limit,)), "at")


def notify(recipient, subject, body="", entity=None, entity_id=None, at=None):
    """Write an 'email' to the outbox (a real system would also send it)."""
    if not recipient or recipient == "Unassigned":
        return
    run_action("INSERT INTO notifications (at, recipient, subject, body, entity, entity_id) VALUES (?, ?, ?, ?, ?, ?)",
               (to_text(at or rules.now()), recipient, subject, body, entity, entity_id))


def get_notifications(recipient=None, limit=200):
    if recipient:
        df = run_query("SELECT * FROM notifications WHERE recipient = ? ORDER BY at DESC, id DESC LIMIT ?",
                       (recipient, limit))
    else:
        df = run_query("SELECT * FROM notifications ORDER BY at DESC, id DESC LIMIT ?", (limit,))
    return dates(df, "at")


def mark_notifications_read(recipient):
    run_action("UPDATE notifications SET is_read = 1 WHERE recipient = ?", (recipient,))


# ---------------------------------------------------------------------------
# Staff, groups, SLA definitions
# ---------------------------------------------------------------------------
def make_email(name):
    return name.lower().replace(" ", ".").replace("'", "") + "@contoso.com.au"


def get_staff(include_leavers=False):
    return run_query("SELECT * FROM staff" + ("" if include_leavers else " WHERE active = 1") + " ORDER BY name")


def get_person(name):
    df = run_query("SELECT * FROM staff WHERE name = ?", (name,))
    return None if df.empty else df.iloc[0]


def add_staff(name, department, job_title, actor="System", at=None, location="Perth CBD"):
    manager = rules.DEPARTMENT_MANAGERS.get(department)
    if manager == name:
        manager = None
    run_action("INSERT INTO staff (name, department, job_title, email, manager, location) VALUES (?, ?, ?, ?, ?, ?)",
               (name, department, job_title, make_email(name), manager, location))
    log_activity("staff", name, actor, "created", f"Added to the staff directory ({department})", at)


def staff_exists(name):
    return get_person(name) is not None


def set_staff_active(name, active, actor):
    run_action("UPDATE staff SET active = ? WHERE name = ?", (int(active), name))
    log_activity("staff", name, actor, "status", "Marked as current staff" if active else "Marked as left the company")


def get_groups():
    groups = run_query("SELECT * FROM assignment_groups ORDER BY name")
    members = run_query("SELECT * FROM group_members ORDER BY member")
    groups["members"] = groups["name"].map(lambda g: members[members["group_name"] == g]["member"].tolist())
    return groups


def group_members(group):
    return run_query("SELECT member FROM group_members WHERE group_name = ? ORDER BY member", (group,))["member"].tolist()


def groups_of(agent):
    return run_query("SELECT group_name FROM group_members WHERE member = ?", (agent,))["group_name"].tolist()


def add_group(name, manager, description, members):
    run_action("INSERT INTO assignment_groups VALUES (?, ?, ?)", (name, manager, description))
    for m in members:
        run_action("INSERT OR IGNORE INTO group_members VALUES (?, ?)", (name, m))


def set_group_members(group, members, actor):
    before = set(group_members(group))
    run_action("DELETE FROM group_members WHERE group_name = ?", (group,))
    for m in members:
        run_action("INSERT INTO group_members VALUES (?, ?)", (group, m))
    added, removed = set(members) - before, before - set(members)
    if added or removed:
        log_activity("group", group, actor, "status",
                     "Members changed: " + ", ".join([f"+{a}" for a in added] + [f"−{r}" for r in removed]))


def get_sla_definitions():
    return run_query("SELECT * FROM sla_definitions ORDER BY priority")


def save_sla_definitions(df, actor):
    for r in df.itertuples():
        run_action("UPDATE sla_definitions SET response_minutes = ?, resolution_hours = ? WHERE priority = ?",
                   (int(r.response_minutes), float(r.resolution_hours), r.priority))
    log_activity("sla", "definitions", actor, "status", "SLA definitions updated")
    rules.set_sla_hours(get_sla_definitions())


def response_minutes():
    df = get_sla_definitions()
    return dict(zip(df["priority"], df["response_minutes"]))


# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------
def get_tickets():
    return dates(run_query("SELECT * FROM tickets ORDER BY id"),
                 "created_at", "updated_at", "resolved_at", "first_response_at", "closed_at")


def get_ticket(ticket_id):
    df = get_tickets()
    df = df[df["id"] == int(ticket_id)]
    return None if df.empty else clean(df.iloc[0])


def tickets_with_sla(now=None):
    return rules.add_sla_columns(get_tickets(), now or rules.now(), response_minutes())


def ticket_number(ticket_id):
    return rules.number("incident", ticket_id)


def add_ticket(title, description, requester, category, impact, urgency, assigned_to="Unassigned",
               actor=None, status="New", created_at=None, resolved_at=None, channel="Phone",
               assignment_group=None, ci_id=None):
    created_at = created_at or rules.now()
    actor = actor or requester
    priority = rules.get_priority(impact, urgency)
    group = assignment_group or rules.CATEGORY_GROUP.get(category, "Service Desk")  # assignment rule
    ticket_id = run_action(
        """INSERT INTO tickets (title, description, requester, category, impact, urgency, priority, status,
           assignment_group, assigned_to, channel, ci_id, created_at, updated_at, resolved_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (title, description, requester, category, impact, urgency, priority, status, group, "Unassigned",
         channel, ci_id, to_text(created_at), to_text(created_at), to_text(resolved_at)))
    number = ticket_number(ticket_id)
    log_activity("ticket", ticket_id, actor, "created",
                 f"Logged via {channel} as {priority} (impact {impact}, urgency {urgency}). "
                 f"Assignment rule routed it to {group}.", created_at)
    notify(requester, f"{number} has been logged", f"We've received '{title}'. Priority {priority}.",
           "ticket", ticket_id, created_at)
    if priority == "P1":
        _propose_major(ticket_id, actor, created_at)
    if assigned_to != "Unassigned":
        update_ticket(ticket_id, actor, at=created_at, assigned_to=assigned_to)
    return ticket_id


FIELD_LABELS = {"status": "State", "assigned_to": "Assigned to", "impact": "Impact", "urgency": "Urgency",
                "priority": "Priority", "assignment_group": "Assignment group", "category": "Category",
                "hold_reason": "On-hold reason", "close_code": "Resolution code", "ci_id": "Configuration item",
                "problem_id": "Problem", "change_id": "Caused by change", "parent_id": "Parent incident",
                "major_state": "Major incident"}


def update_ticket(ticket_id, actor, at=None, **changes):
    """
    Change one or more fields, e.g. update_ticket(5, "Mei Chen", status="Resolved").
    Only fields that really changed are saved, each change is logged, and the
    business rules run (like ServiceNow 'business rules' on the incident table):
      - impact/urgency changed  -> priority recalculated; P1 proposes a major incident
      - first pick-up           -> response SLA time recorded
      - group changed           -> reassignment count +1, assignee cleared if not in group
      - resolved                -> resolved time set, caller notified, child incidents resolved
      - re-opened               -> resolved time cleared
    """
    current = run_query("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).iloc[0]
    at = at or rules.now()

    def same(a, b):
        return (pd.isna(a) and (b is None or b == "")) or a == b

    new = {k: v for k, v in changes.items() if not same(current[k], v)}
    if not new:
        return False

    if "impact" in new or "urgency" in new:
        priority = rules.get_priority(new.get("impact", current["impact"]), new.get("urgency", current["urgency"]))
        if priority != current["priority"]:
            new["priority"] = priority

    if "assignment_group" in new:
        new["reassign_count"] = int(current["reassign_count"]) + 1
        assignee = new.get("assigned_to", current["assigned_to"])
        if assignee != "Unassigned" and assignee not in group_members(new["assignment_group"]):
            new["assigned_to"] = "Unassigned"

    picked_up = new.get("assigned_to", "Unassigned") != "Unassigned" or new.get("status") == "In Progress"
    if picked_up and pd.isna(current["first_response_at"]):
        new["first_response_at"] = to_text(at)

    if "status" in new:
        if new["status"] == "Resolved":
            new["resolved_at"] = to_text(at)
        elif new["status"] in rules.OPEN_STATUSES:
            new["resolved_at"] = None
            new["closed_at"] = None
            new["close_code"] = None
        if new["status"] == "Closed":
            new["closed_at"] = to_text(at)
        if new["status"] != "On Hold" and pd.notna(current["hold_reason"]):
            new["hold_reason"] = None

    new["updated_at"] = to_text(at)
    run_action(f"UPDATE tickets SET {', '.join(f'{f} = ?' for f in new)} WHERE id = ?", (*new.values(), ticket_id))

    number = ticket_number(ticket_id)
    for field, label in FIELD_LABELS.items():
        if field in new and field not in ("close_code",):
            old_v, new_v = current[field], new[field]
            show = lambda v: "—" if v is None or (not isinstance(v, str) and pd.isna(v)) or v == "" else v
            if field in ("problem_id",) and new_v:
                new_v = rules.number("problem", new_v)
            if field in ("change_id",) and new_v:
                new_v = rules.number("change", new_v)
            if field in ("parent_id",) and new_v:
                new_v = ticket_number(new_v)
            if field == "ci_id":
                old_v, new_v = ci_name(old_v), ci_name(new_v)
            kind = "assigned" if field in ("assigned_to", "assignment_group") else field
            log_activity("ticket", ticket_id, actor, kind, f"{label}: {show(old_v)} → {show(new_v)}", at)

    if new.get("assigned_to", "Unassigned") != "Unassigned" and new["assigned_to"] != actor:
        notify(new["assigned_to"], f"{number} assigned to you", current["title"], "ticket", ticket_id, at)
    if new.get("priority") == "P1" and not current["major_state"]:
        _propose_major(ticket_id, actor, at)
    if new.get("status") == "Resolved":
        notify(current["requester"], f"{number} has been resolved",
               "If it's still not working, reply or reopen it from the portal within 3 days.", "ticket", ticket_id, at)
        children = run_query("SELECT id FROM tickets WHERE parent_id = ? AND status IN ('New','In Progress','On Hold')",
                             (ticket_id,))
        for child in children["id"]:
            log_activity("ticket", int(child), actor, "resolution", f"Resolved because parent {number} was resolved.", at)
            update_ticket(int(child), actor, at=at, status="Resolved",
                          close_code=new.get("close_code") or current["close_code"] or "Solved (permanently)")
        if current["major_state"] == "Accepted":
            update_ticket(ticket_id, actor, at=at, major_state="Resolved")
    return True


def add_ticket_note(ticket_id, actor, text, kind="note", at=None):
    """kind: 'note' = internal work note, 'comment' = visible to the caller, 'resolution', 'comms'."""
    log_activity("ticket", ticket_id, actor, kind, text, at)
    run_action("UPDATE tickets SET updated_at = ? WHERE id = ?", (to_text(at or rules.now()), ticket_id))
    t = run_query("SELECT requester, title, assigned_to FROM tickets WHERE id = ?", (ticket_id,)).iloc[0]
    if kind == "comment":
        target = t["assigned_to"] if actor == t["requester"] else t["requester"]
        notify(target, f"New comment on {ticket_number(ticket_id)}", text, "ticket", ticket_id, at)


def get_children(ticket_id):
    return dates(run_query("SELECT * FROM tickets WHERE parent_id = ? ORDER BY id", (ticket_id,)), "created_at")


def set_csat(ticket_id, score, actor):
    run_action("UPDATE tickets SET csat = ? WHERE id = ?", (int(score), ticket_id))
    log_activity("ticket", ticket_id, actor, "note", f"Customer satisfaction survey: {score}/5 ⭐")


def run_auto_close(actor="System (scheduled job)"):
    """Scheduled job: close incidents that were resolved more than 3 days ago."""
    cutoff = to_text(rules.now() - timedelta(hours=rules.AUTO_CLOSE_HOURS))
    due = run_query("SELECT id, resolved_at FROM tickets WHERE status = 'Resolved' AND resolved_at < ?", (cutoff,))
    for r in due.itertuples():
        at = pd.Timestamp(r.resolved_at) + timedelta(hours=rules.AUTO_CLOSE_HOURS)
        update_ticket(int(r.id), actor, at=min(at, rules.now()), status="Closed")
    return len(due)


# ---------------------------------------------------------------------------
# Major incident management
# ---------------------------------------------------------------------------
def _propose_major(ticket_id, actor, at):
    run_action("UPDATE tickets SET major_state = 'Proposed' WHERE id = ?", (ticket_id,))
    log_activity("ticket", ticket_id, actor, "major_state",
                 "Major incident: — → Proposed (business rule: every P1 is proposed as a major incident)", at)
    notify(rules.MAJOR_INCIDENT_MANAGER, f"Major incident proposed: {ticket_number(ticket_id)}",
           "Review and accept or reject in the Major Incidents workbench.", "ticket", ticket_id, at)


def propose_major(ticket_id, actor):
    _propose_major(ticket_id, actor, rules.now())


def accept_major(ticket_id, actor, impact_text, bridge, at=None):
    at = at or rules.now()
    run_action("UPDATE tickets SET major_state = 'Accepted', updated_at = ? WHERE id = ?", (to_text(at), ticket_id))
    run_action("""INSERT OR REPLACE INTO major_incidents (ticket_id, manager, bridge, business_impact, accepted_at,
                  next_update_at) VALUES (?, ?, ?, ?, ?, ?)""",
               (ticket_id, actor, bridge, impact_text, to_text(at),
                to_text(at + timedelta(minutes=rules.COMMS_INTERVAL_MINUTES))))
    run_action("DELETE FROM major_tasks WHERE ticket_id = ?", (ticket_id,))
    for step in rules.MAJOR_PLAYBOOK:
        run_action("INSERT INTO major_tasks (ticket_id, step) VALUES (?, ?)", (ticket_id, step))
    log_activity("ticket", ticket_id, actor, "major_state", f"Major incident: Proposed → Accepted. Bridge: {bridge}", at)
    for person in rules.MAJOR_STAKEHOLDERS:
        notify(person, f"MAJOR INCIDENT {ticket_number(ticket_id)} declared", impact_text, "ticket", ticket_id, at)


def reject_major(ticket_id, actor, reason):
    run_action("UPDATE tickets SET major_state = '' WHERE id = ?", (ticket_id,))
    log_activity("ticket", ticket_id, actor, "major_state", f"Major incident proposal rejected: {reason}")


def get_major(ticket_id):
    df = dates(run_query("SELECT * FROM major_incidents WHERE ticket_id = ?", (ticket_id,)),
               "accepted_at", "next_update_at", "pir_done_at")
    return None if df.empty else df.iloc[0]


def get_major_tasks(ticket_id):
    return run_query("SELECT * FROM major_tasks WHERE ticket_id = ? ORDER BY id", (ticket_id,))


def set_major_task(task_id, done, actor, at=None):
    run_action("UPDATE major_tasks SET done = ? WHERE id = ?", (int(done), task_id))
    t = run_query("SELECT * FROM major_tasks WHERE id = ?", (task_id,)).iloc[0]
    log_activity("ticket", int(t["ticket_id"]), actor, "task", f"{'Completed' if done else 'Re-opened'}: {t['step']}", at)


def send_major_update(ticket_id, actor, text, at=None):
    at = at or rules.now()
    add_ticket_note(ticket_id, actor, text, kind="comms", at=at)
    run_action("UPDATE major_incidents SET next_update_at = ? WHERE ticket_id = ?",
               (to_text(at + timedelta(minutes=rules.COMMS_INTERVAL_MINUTES)), ticket_id))
    for person in rules.MAJOR_STAKEHOLDERS:
        notify(person, f"Update on major incident {ticket_number(ticket_id)}", text, "ticket", ticket_id, at)


def save_pir(ticket_id, actor, summary, root_cause, actions, lessons, at=None):
    at = at or rules.now()
    run_action("""UPDATE major_incidents SET pir_summary = ?, pir_root_cause = ?, pir_actions = ?, pir_lessons = ?,
                  pir_done_at = ? WHERE ticket_id = ?""",
               (summary, root_cause, actions, lessons, to_text(at), ticket_id))
    update_ticket(ticket_id, actor, at=at, major_state="PIR complete")


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
def get_assets():
    return dates(run_query("SELECT * FROM assets ORDER BY asset_tag"), "purchase_date")


def next_asset_tag(asset_type):
    prefix = rules.ASSET_TAG_PREFIX[asset_type]
    count = run_query("SELECT COUNT(*) AS n FROM assets WHERE asset_type = ?", (asset_type,))["n"][0]
    return f"{prefix}-{count + 1:04d}"


def add_asset(asset_type, model, assigned_to, status, purchase_date, serial_number="", actor="System", at=None,
              note=None):
    tag = next_asset_tag(asset_type)
    asset_id = run_action(
        """INSERT INTO assets (asset_tag, asset_type, model, serial_number, assigned_to, status, purchase_date)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (tag, asset_type, model, serial_number, assigned_to, status, purchase_date.strftime("%Y-%m-%d")))
    message = f"Added to the register as '{status}'" + (f" and assigned to {assigned_to}" if assigned_to else "")
    log_activity("asset", asset_id, actor, "created", message + (f" · {note}" if note else ""), at)
    return asset_id, tag


def update_asset(asset_id, assigned_to, status, actor, note=None):
    current = run_query("SELECT * FROM assets WHERE id = ?", (asset_id,)).iloc[0]
    run_action("UPDATE assets SET assigned_to = ?, status = ? WHERE id = ?", (assigned_to, status, asset_id))
    old_holder = current["assigned_to"]
    parts = []
    if old_holder and old_holder != assigned_to:
        parts.append(f"Returned by {old_holder}")
    if assigned_to and assigned_to != old_holder:
        parts.append(f"Assigned to {assigned_to}")
    if status != current["status"]:
        parts.append(f"Status: {current['status']} → {status}")
    if note:
        parts.append(note)
    if parts:
        log_activity("asset", asset_id, actor, "status", " · ".join(parts))


def get_assets_held_by(person_name):
    return dates(run_query("SELECT * FROM assets WHERE assigned_to = ? AND status = 'In use' ORDER BY asset_tag",
                           (person_name,)), "purchase_date")


# ---------------------------------------------------------------------------
# Onboarding / offboarding checklists
# ---------------------------------------------------------------------------
def checklist_number(checklist_id, process):
    return f"{'ONB' if process == 'Onboarding' else 'OFF'}-{int(checklist_id):04d}"


def create_checklist(person_name, process, department, key_date, actor="System", at=None):
    checklist_id = run_action(
        "INSERT INTO checklists (person_name, process, department, key_date, created_at) VALUES (?, ?, ?, ?, ?)",
        (person_name, process, department, key_date.strftime("%Y-%m-%d"), to_text(at or rules.now())))
    template = rules.ONBOARDING_TASKS if process == "Onboarding" else rules.OFFBOARDING_TASKS
    for area, task in template:
        run_action("INSERT INTO checklist_tasks (checklist_id, area, task) VALUES (?, ?, ?)", (checklist_id, area, task))
    if process == "Offboarding":
        for asset in get_assets_held_by(person_name).itertuples():
            run_action("INSERT INTO checklist_tasks (checklist_id, area, task, asset_id) VALUES (?, 'Equipment', ?, ?)",
                       (checklist_id, f"Collect {asset.asset_type.lower()} {asset.asset_tag} ({asset.model})", asset.id))
    day_word = "starting" if process == "Onboarding" else "last day"
    log_activity("checklist", checklist_id, actor, "created",
                 f"{process} started for {person_name} ({day_word} {key_date:%d %b %Y})", at)
    return checklist_id


CHECKLIST_SUMMARY_SQL = """
    SELECT c.id, c.person_name, c.process, c.department, c.key_date,
           COUNT(t.id) AS total_tasks, COALESCE(SUM(t.done), 0) AS done_tasks
    FROM checklists c LEFT JOIN checklist_tasks t ON t.checklist_id = c.id
"""


def get_checklists():
    return dates(run_query(CHECKLIST_SUMMARY_SQL + " GROUP BY c.id ORDER BY c.key_date"), "key_date")


def get_checklist(checklist_id):
    return dates(run_query(CHECKLIST_SUMMARY_SQL + " WHERE c.id = ? GROUP BY c.id", (checklist_id,)), "key_date").iloc[0]


def get_tasks(checklist_id):
    return run_query("SELECT * FROM checklist_tasks WHERE checklist_id = ? ORDER BY id", (checklist_id,))


def set_task_done(task_id, done, actor="System", at=None):
    run_action("UPDATE checklist_tasks SET done = ? WHERE id = ?", (int(done), task_id))
    task = run_query("SELECT * FROM checklist_tasks WHERE id = ?", (task_id,)).iloc[0]
    checklist_id = int(task["checklist_id"])
    log_activity("checklist", checklist_id, actor, "task", f"{'Completed' if done else 'Re-opened'}: {task['task']}", at)
    if done and pd.notna(task["asset_id"]):
        update_asset(int(task["asset_id"]), None, "In stock", actor,
                     note=f"Collected during offboarding ({checklist_number(checklist_id, 'Offboarding')})")
    checklist = get_checklist(checklist_id)
    if checklist["done_tasks"] == checklist["total_tasks"]:
        log_activity("checklist", checklist_id, actor, "completed", f"{checklist['process']} completed 🎉", at)
        if checklist["process"] == "Offboarding":
            set_staff_active(checklist["person_name"], False, actor)
    elif checklist["process"] == "Offboarding":
        person = get_person(checklist["person_name"])
        if person is not None and not person["active"]:
            set_staff_active(checklist["person_name"], True, actor)


# ---------------------------------------------------------------------------
# Small lookup used by several modules
# ---------------------------------------------------------------------------
def ci_name(ci_id):
    if ci_id is None or (not isinstance(ci_id, str) and pd.isna(ci_id)):
        return None
    df = run_query("SELECT name FROM cis WHERE id = ?", (int(ci_id),))
    return None if df.empty else df["name"][0]
