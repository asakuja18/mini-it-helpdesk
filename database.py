"""
database.py
-----------
Every piece of code that reads from or writes to the SQLite database lives here.
The screens (app.py) never write SQL themselves - they call these functions.

SQLite = a whole database stored in one file (helpdesk.db). No server needed, which
makes it perfect for a free demo app.
"""

import sqlite3
from contextlib import closing

import pandas as pd

import helpdesk_rules as rules

DB_PATH = "helpdesk.db"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


# ---------------------------------------------------------------------------
# Two small helpers that every other function uses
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
    """SQLite has no date type, so we store dates as text like '2026-12-15 10:30:00'."""
    return dt.strftime(TIME_FORMAT) if dt else None


# ---------------------------------------------------------------------------
# Tables
# The '?' marks in SQL below are placeholders. We pass values separately,
# which protects against SQL injection (a common interview question!).
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS staff (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    department  TEXT NOT NULL,
    job_title   TEXT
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
    asset_id      INTEGER REFERENCES assets(id),  -- only for 'return equipment' tasks
    done          INTEGER NOT NULL DEFAULT 0      -- 0 = not done, 1 = done
);
"""


def create_tables():
    with closing(get_connection()) as conn:
        conn.executescript(SCHEMA)


def drop_tables():
    """Delete all tables (used by 'Reset demo data')."""
    with closing(get_connection()) as conn:
        conn.executescript("""
            DROP TABLE IF EXISTS checklist_tasks;
            DROP TABLE IF EXISTS checklists;
            DROP TABLE IF EXISTS assets;
            DROP TABLE IF EXISTS tickets;
            DROP TABLE IF EXISTS staff;
        """)


def is_empty():
    return run_query("SELECT COUNT(*) AS n FROM tickets")["n"][0] == 0


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------
def get_staff():
    return run_query("SELECT * FROM staff ORDER BY name")


def add_staff(name, department, job_title):
    return run_action(
        "INSERT INTO staff (name, department, job_title) VALUES (?, ?, ?)",
        (name, department, job_title),
    )


def staff_exists(name):
    return not run_query("SELECT id FROM staff WHERE name = ?", (name,)).empty


# ---------------------------------------------------------------------------
# Tickets
# ---------------------------------------------------------------------------
def get_tickets():
    df = run_query("SELECT * FROM tickets ORDER BY id")
    # Turn the date text back into real dates so we can do maths with them.
    for col in ["created_at", "updated_at", "resolved_at"]:
        df[col] = pd.to_datetime(df[col])
    return df


def add_ticket(title, description, requester, category, impact, urgency,
               assigned_to="Unassigned", status="New", created_at=None, resolved_at=None):
    created_at = created_at or rules.now()
    priority = rules.get_priority(impact, urgency)  # worked out, never typed in
    return run_action(
        """INSERT INTO tickets
           (title, description, requester, category, impact, urgency, priority,
            status, assigned_to, created_at, updated_at, resolved_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (title, description, requester, category, impact, urgency, priority,
         status, assigned_to, to_text(created_at), to_text(resolved_at or created_at),
         to_text(resolved_at)),
    )


def update_ticket(ticket_id, status, assigned_to):
    current = run_query("SELECT status, resolved_at FROM tickets WHERE id = ?", (ticket_id,))
    old_status = current["status"][0]
    old_resolved_at = current["resolved_at"][0]

    time_now = to_text(rules.now())
    if status == "Resolved":
        # Keep the original resolved time if it was already resolved.
        resolved_at = old_resolved_at if old_status == "Resolved" else time_now
    else:
        resolved_at = None  # re-opened (or still open): clear the resolved time

    run_action(
        "UPDATE tickets SET status = ?, assigned_to = ?, updated_at = ?, resolved_at = ? WHERE id = ?",
        (status, assigned_to, time_now, resolved_at, ticket_id),
    )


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


def add_asset(asset_type, model, assigned_to, status, purchase_date):
    tag = next_asset_tag(asset_type)
    run_action(
        """INSERT INTO assets (asset_tag, asset_type, model, assigned_to, status, purchase_date)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (tag, asset_type, model, assigned_to, status, purchase_date.strftime("%Y-%m-%d")),
    )
    return tag


def update_asset(asset_id, assigned_to, status):
    run_action(
        "UPDATE assets SET assigned_to = ?, status = ? WHERE id = ?",
        (assigned_to, status, asset_id),
    )


def get_assets_held_by(person_name):
    return run_query(
        "SELECT * FROM assets WHERE assigned_to = ? AND status = 'In use'", (person_name,)
    )


# ---------------------------------------------------------------------------
# Onboarding / offboarding checklists
# ---------------------------------------------------------------------------
def create_checklist(person_name, process, department, key_date):
    """
    Create the checklist AND all of its tasks in one go.
    For a leaver we look up every asset they hold and add a 'Return ...' task for each.
    """
    checklist_id = run_action(
        """INSERT INTO checklists (person_name, process, department, key_date, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (person_name, process, department, key_date.strftime("%Y-%m-%d"), to_text(rules.now())),
    )

    template = rules.ONBOARDING_TASKS if process == "Onboarding" else rules.OFFBOARDING_TASKS
    for area, task in template:
        run_action(
            "INSERT INTO checklist_tasks (checklist_id, area, task) VALUES (?, ?, ?)",
            (checklist_id, area, task),
        )

    if process == "Offboarding":
        for asset in get_assets_held_by(person_name).itertuples():
            run_action(
                """INSERT INTO checklist_tasks (checklist_id, area, task, asset_id)
                   VALUES (?, 'Equipment', ?, ?)""",
                (checklist_id, f"Collect {asset.asset_type.lower()} {asset.asset_tag} ({asset.model})", asset.id),
            )
    return checklist_id


def get_checklists():
    """All checklists with a count of total and completed tasks (a GROUP BY query)."""
    return run_query("""
        SELECT c.id, c.person_name, c.process, c.department, c.key_date,
               COUNT(t.id)              AS total_tasks,
               COALESCE(SUM(t.done), 0) AS done_tasks
        FROM checklists c
        LEFT JOIN checklist_tasks t ON t.checklist_id = c.id
        GROUP BY c.id
        ORDER BY c.key_date
    """)


def get_tasks(checklist_id):
    return run_query(
        "SELECT * FROM checklist_tasks WHERE checklist_id = ? ORDER BY id", (checklist_id,)
    )


def set_task_done(task_id, done):
    """
    Tick or untick a task. If the task is 'return this laptop' and it is ticked,
    the asset register is updated too: the laptop goes back 'In stock' with no owner.
    """
    run_action("UPDATE checklist_tasks SET done = ? WHERE id = ?", (int(done), task_id))

    task = run_query("SELECT asset_id FROM checklist_tasks WHERE id = ?", (task_id,))
    asset_id = task["asset_id"][0]
    if done and pd.notna(asset_id):
        update_asset(int(asset_id), None, "In stock")
