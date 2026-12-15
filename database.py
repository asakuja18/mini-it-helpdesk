"""
database.py
-----------
Every piece of code that reads from or writes to the SQLite database lives here.
The screens never write SQL themselves - they call these functions.

SQLite = a whole database stored in one file (helpdesk.db). No server needed,
which makes it perfect for a free demo app.

Every change (a ticket update, an asset being returned, a task ticked) is also
written to the 'activity' table. That gives each record a full history,
the same "audit trail" idea real ITSM tools like ServiceNow use.
"""

import sqlite3
from contextlib import closing

import pandas as pd

import helpdesk_rules as rules

DB_PATH = "helpdesk.db"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


# ---------------------------------------------------------------------------
# Small helpers that every other function uses
# ---------------------------------------------------------------------------
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")  # make SQLite respect table links
    return conn


def run_query(sql, params=()):
    """Run a SELECT and return the result as a pandas DataFrame (a table)."""
    with closing(get_connection()) as conn:
        return pd.read_sql_query(sql, conn, params=params)


def run_action(sql, params=()):
    """Run an INSERT / UPDATE / DELETE, save it, and return the new row's id."""
    with closing(get_connection()) as conn:
        with conn:  # 'with conn' = commit if it works, undo if it fails
            cursor = conn.execute(sql, params)
            return cursor.lastrowid


def to_text(dt):
    """SQLite has no date type, so dates are stored as text like '2026-12-15 10:30:00'."""
    if dt is None or pd.isna(dt):
        return None
    return dt.strftime(TIME_FORMAT)


# ---------------------------------------------------------------------------
# Tables
# The '?' marks in SQL are placeholders. Values are passed separately, which
# protects against SQL injection (a common interview question!).
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS staff (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    department  TEXT NOT NULL,
    job_title   TEXT,
    email       TEXT,
    active      INTEGER NOT NULL DEFAULT 1      -- 1 = current staff, 0 = has left
);

CREATE TABLE IF NOT EXISTS tickets (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    description  TEXT,
    requester    TEXT NOT NULL,
    category     TEXT NOT NULL,
    impact       TEXT NOT NULL,
    urgency      TEXT NOT NULL,
    priority     TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'New',
    assigned_to  TEXT NOT NULL DEFAULT 'Unassigned',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    resolved_at  TEXT
);

CREATE TABLE IF NOT EXISTS assets (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_tag      TEXT NOT NULL UNIQUE,
    asset_type     TEXT NOT NULL,
    model          TEXT NOT NULL,
    serial_number  TEXT,
    assigned_to    TEXT,
    status         TEXT NOT NULL,
    purchase_date  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checklists (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    person_name  TEXT NOT NULL,
    process      TEXT NOT NULL,      -- 'Onboarding' or 'Offboarding'
    department   TEXT,
    key_date     TEXT NOT NULL,      -- start date or last day
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checklist_tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    checklist_id  INTEGER NOT NULL REFERENCES checklists(id) ON DELETE CASCADE,
    area          TEXT NOT NULL,     -- Accounts / Equipment / Access / Welcome
    task          TEXT NOT NULL,
    asset_id      INTEGER REFERENCES assets(id),  -- only for 'collect equipment' tasks
    done          INTEGER NOT NULL DEFAULT 0      -- 0 = not done, 1 = done
);

-- One row per thing that happened: the audit trail / history.
CREATE TABLE IF NOT EXISTS activity (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entity     TEXT NOT NULL,      -- 'ticket', 'asset', 'checklist' or 'staff'
    entity_id  TEXT NOT NULL,      -- ticket id, asset id, checklist id or person's name
    at         TEXT NOT NULL,
    actor      TEXT NOT NULL,      -- who did it
    kind       TEXT NOT NULL,      -- created / status / assigned / note / resolution ...
    message    TEXT NOT NULL
);
"""

ALL_TABLES = ["activity", "checklist_tasks", "checklists", "assets", "tickets", "staff"]


def create_tables():
    with closing(get_connection()) as conn:
        conn.executescript(SCHEMA)


def drop_tables():
    """Delete all tables (used by 'Reset demo data')."""
    with closing(get_connection()) as conn:
        conn.executescript("".join(f"DROP TABLE IF EXISTS {t};" for t in ALL_TABLES))


def schema_is_current():
    """True if the database has the latest tables and columns (an older version may be on disk)."""
    columns = run_query("PRAGMA table_info(staff)")["name"].tolist()
    tables = run_query("SELECT name FROM sqlite_master WHERE type = 'table'")["name"].tolist()
    return "active" in columns and "activity" in tables


def is_empty():
    return run_query("SELECT COUNT(*) AS n FROM tickets")["n"][0] == 0


# ---------------------------------------------------------------------------
# Activity log (history)
# ---------------------------------------------------------------------------
def log_activity(entity, entity_id, actor, kind, message, at=None):
    run_action(
        "INSERT INTO activity (entity, entity_id, at, actor, kind, message) VALUES (?, ?, ?, ?, ?, ?)",
        (entity, str(entity_id), to_text(at or rules.now()), actor, kind, message),
    )


def get_activity(entity, entity_id):
    df = run_query(
        "SELECT * FROM activity WHERE entity = ? AND entity_id = ? ORDER BY at DESC, id DESC",
        (entity, str(entity_id)),
    )
    df["at"] = pd.to_datetime(df["at"])
    return df


def get_recent_activity(limit=10):
    df = run_query("SELECT * FROM activity ORDER BY at DESC, id DESC LIMIT ?", (limit,))
    df["at"] = pd.to_datetime(df["at"])
    return df


# ---------------------------------------------------------------------------
# Staff (people directory)
# ---------------------------------------------------------------------------
def make_email(name):
    return name.lower().replace(" ", ".").replace("'", "") + "@contoso.com.au"


def get_staff(include_leavers=False):
    sql = "SELECT * FROM staff" + ("" if include_leavers else " WHERE active = 1") + " ORDER BY name"
    return run_query(sql)


def get_person(name):
    df = run_query("SELECT * FROM staff WHERE name = ?", (name,))
    return None if df.empty else df.iloc[0]


def add_staff(name, department, job_title, actor="System", at=None):
    run_action(
        "INSERT INTO staff (name, department, job_title, email) VALUES (?, ?, ?, ?)",
        (name, department, job_title, make_email(name)),
    )
    log_activity("staff", name, actor, "created", f"Added to the staff directory ({department})", at)


def staff_exists(name):
    return get_person(name) is not None


def set_staff_active(name, active, actor):
    run_action("UPDATE staff SET active = ? WHERE name = ?", (int(active), name))
    log_activity("staff", name, actor, "status", "Marked as current staff" if active else "Marked as left the company")


# ---------------------------------------------------------------------------
# Tickets
# ---------------------------------------------------------------------------
def get_tickets():
    df = run_query("SELECT * FROM tickets ORDER BY id")
    # Turn the date text back into real dates so we can do maths with them.
    for col in ["created_at", "updated_at", "resolved_at"]:
        df[col] = pd.to_datetime(df[col])
    return df


def ticket_number(ticket_id):
    """Show ticket ids like real systems do: 7 -> INC0007."""
    return f"INC{int(ticket_id):04d}"


def add_ticket(title, description, requester, category, impact, urgency,
               assigned_to="Unassigned", actor=None, status="New",
               created_at=None, resolved_at=None):
    created_at = created_at or rules.now()
    actor = actor or requester  # no agent given = the user raised it themselves
    priority = rules.get_priority(impact, urgency)  # worked out, never typed in
    ticket_id = run_action(
        """INSERT INTO tickets
           (title, description, requester, category, impact, urgency, priority,
            status, assigned_to, created_at, updated_at, resolved_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (title, description, requester, category, impact, urgency, priority,
         status, assigned_to, to_text(created_at), to_text(resolved_at or created_at),
         to_text(resolved_at)),
    )
    log_activity("ticket", ticket_id, actor, "created",
                 f"Logged ticket as {priority} (impact {impact}, urgency {urgency})", created_at)
    if assigned_to != "Unassigned":
        log_activity("ticket", ticket_id, actor, "assigned", f"Assigned to: Unassigned → {assigned_to}", created_at)
    return ticket_id


def update_ticket(ticket_id, actor, at=None, **changes):
    """
    Change one or more fields, e.g. update_ticket(5, "Mei Chen", status="Resolved").
    Only fields that really changed are saved, and each change is written to the
    activity log, e.g. "Status: Waiting → Resolved".
    """
    current = run_query("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).iloc[0]
    at = at or rules.now()
    new = {k: v for k, v in changes.items() if v != current[k]}
    if not new:
        return False

    # Impact or urgency changed? Work the priority out again from the matrix.
    if "impact" in new or "urgency" in new:
        priority = rules.get_priority(new.get("impact", current["impact"]),
                                      new.get("urgency", current["urgency"]))
        if priority != current["priority"]:
            new["priority"] = priority

    # Resolved time: set when resolved, cleared when re-opened.
    if "status" in new:
        new["resolved_at"] = to_text(at) if new["status"] == "Resolved" else None

    new["updated_at"] = to_text(at)
    set_clause = ", ".join(f"{field} = ?" for field in new)
    run_action(f"UPDATE tickets SET {set_clause} WHERE id = ?", (*new.values(), ticket_id))

    labels = {"status": "Status", "assigned_to": "Assigned to", "impact": "Impact",
              "urgency": "Urgency", "priority": "Priority"}
    for field, label in labels.items():
        if field in new:
            kind = "assigned" if field == "assigned_to" else field
            log_activity("ticket", ticket_id, actor, kind, f"{label}: {current[field]} → {new[field]}", at)
    return True


def add_ticket_note(ticket_id, actor, text, kind="note", at=None):
    log_activity("ticket", ticket_id, actor, kind, text, at)
    run_action("UPDATE tickets SET updated_at = ? WHERE id = ?", (to_text(at or rules.now()), ticket_id))


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
def get_assets():
    df = run_query("SELECT * FROM assets ORDER BY asset_tag")
    df["purchase_date"] = pd.to_datetime(df["purchase_date"])
    return df


def next_asset_tag(asset_type):
    """Make the next tag, e.g. LAP-0015 after LAP-0014."""
    prefix = rules.ASSET_TAG_PREFIX[asset_type]
    count = run_query("SELECT COUNT(*) AS n FROM assets WHERE asset_type = ?", (asset_type,))["n"][0]
    return f"{prefix}-{count + 1:04d}"


def add_asset(asset_type, model, assigned_to, status, purchase_date, serial_number="",
              actor="System", at=None):
    tag = next_asset_tag(asset_type)
    asset_id = run_action(
        """INSERT INTO assets (asset_tag, asset_type, model, serial_number, assigned_to, status, purchase_date)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (tag, asset_type, model, serial_number, assigned_to, status, purchase_date.strftime("%Y-%m-%d")),
    )
    message = f"Added to the register as '{status}'"
    if assigned_to:
        message += f" and assigned to {assigned_to}"
    log_activity("asset", asset_id, actor, "created", message, at)
    return asset_id, tag


def update_asset(asset_id, assigned_to, status, actor, note=None):
    """
    Change who holds an asset and/or its status, and log what happened, e.g.
    'Returned by Aisha Khan → In stock'.
    """
    current = run_query("SELECT * FROM assets WHERE id = ?", (asset_id,)).iloc[0]
    run_action("UPDATE assets SET assigned_to = ?, status = ? WHERE id = ?",
               (assigned_to, status, asset_id))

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
    df = run_query("SELECT * FROM assets WHERE assigned_to = ? AND status = 'In use' ORDER BY asset_tag",
                   (person_name,))
    df["purchase_date"] = pd.to_datetime(df["purchase_date"])
    return df


# ---------------------------------------------------------------------------
# Onboarding / offboarding checklists
# ---------------------------------------------------------------------------
def checklist_number(checklist_id, process):
    return f"{'ONB' if process == 'Onboarding' else 'OFF'}-{int(checklist_id):04d}"


def create_checklist(person_name, process, department, key_date, actor="System", at=None):
    """
    Create the checklist AND all of its tasks in one go.
    For a leaver, look up every asset they hold and add a 'Collect ...' task for each.
    """
    checklist_id = run_action(
        """INSERT INTO checklists (person_name, process, department, key_date, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (person_name, process, department, key_date.strftime("%Y-%m-%d"), to_text(at or rules.now())),
    )

    template = rules.ONBOARDING_TASKS if process == "Onboarding" else rules.OFFBOARDING_TASKS
    for area, task in template:
        run_action("INSERT INTO checklist_tasks (checklist_id, area, task) VALUES (?, ?, ?)",
                   (checklist_id, area, task))

    if process == "Offboarding":
        for asset in get_assets_held_by(person_name).itertuples():
            run_action(
                """INSERT INTO checklist_tasks (checklist_id, area, task, asset_id)
                   VALUES (?, 'Equipment', ?, ?)""",
                (checklist_id, f"Collect {asset.asset_type.lower()} {asset.asset_tag} ({asset.model})", asset.id),
            )

    day_word = "starting" if process == "Onboarding" else "last day"
    log_activity("checklist", checklist_id, actor, "created",
                 f"{process} started for {person_name} ({day_word} {key_date:%d %b %Y})", at)
    return checklist_id


CHECKLIST_SUMMARY_SQL = """
    SELECT c.id, c.person_name, c.process, c.department, c.key_date,
           COUNT(t.id)              AS total_tasks,
           COALESCE(SUM(t.done), 0) AS done_tasks
    FROM checklists c
    LEFT JOIN checklist_tasks t ON t.checklist_id = c.id
"""


def get_checklists():
    """All checklists with a count of total and completed tasks (a GROUP BY query)."""
    df = run_query(CHECKLIST_SUMMARY_SQL + " GROUP BY c.id ORDER BY c.key_date")
    df["key_date"] = pd.to_datetime(df["key_date"])
    return df


def get_checklist(checklist_id):
    df = run_query(CHECKLIST_SUMMARY_SQL + " WHERE c.id = ? GROUP BY c.id", (checklist_id,))
    df["key_date"] = pd.to_datetime(df["key_date"])
    return df.iloc[0]


def get_tasks(checklist_id):
    return run_query("SELECT * FROM checklist_tasks WHERE checklist_id = ? ORDER BY id", (checklist_id,))


def set_task_done(task_id, done, actor="System", at=None):
    """
    Tick or untick a task, and keep the rest of the system in step:
      - a ticked 'Collect laptop LAP-0003' task puts that laptop back In stock
      - a fully completed offboarding marks the person as 'left'
    """
    run_action("UPDATE checklist_tasks SET done = ? WHERE id = ?", (int(done), task_id))
    task = run_query("SELECT * FROM checklist_tasks WHERE id = ?", (task_id,)).iloc[0]
    checklist_id = int(task["checklist_id"])
    log_activity("checklist", checklist_id, actor, "task",
                 f"{'Completed' if done else 'Re-opened'}: {task['task']}", at)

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
            set_staff_active(checklist["person_name"], True, actor)  # un-ticked: not finished
