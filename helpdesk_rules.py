"""
helpdesk_rules.py
-----------------
The "business rules" of the helpdesk, kept separate from the screens and the database.

Why a separate file? If the business changes a rule (for example P2 tickets must be
fixed in 6 hours instead of 8), you change it in ONE place and the whole app follows.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

# The hosting server runs on UTC time, so we always work in Perth time.
LOCAL_TIMEZONE = ZoneInfo("Australia/Perth")


def now():
    """Current Perth date and time, without seconds fractions or timezone label."""
    return datetime.now(LOCAL_TIMEZONE).replace(tzinfo=None, microsecond=0)


# ---------------------------------------------------------------------------
# Lists of allowed values (used in drop-downs and for checking input)
# ---------------------------------------------------------------------------
IMPACT_LEVELS = ["High", "Medium", "Low"]
URGENCY_LEVELS = ["High", "Medium", "Low"]
PRIORITIES = ["P1", "P2", "P3", "P4"]
TICKET_STATUSES = ["New", "In Progress", "Waiting", "Resolved"]
OPEN_STATUSES = ["New", "In Progress", "Waiting"]
TICKET_CATEGORIES = [
    "Hardware", "Software", "Network", "Account & access", "Email", "Printer", "Security",
]
TECHNICIANS = ["Unassigned", "Priya Sharma", "Jack Wilson", "Mei Chen", "Tom O'Brien"]

ASSET_TYPES = ["Laptop", "Phone", "Licence"]
ASSET_STATUSES = ["In use", "In stock", "Repair", "Retired"]
ASSET_TAG_PREFIX = {"Laptop": "LAP", "Phone": "PHN", "Licence": "LIC"}

DEPARTMENTS = ["Finance", "Sales", "Marketing", "Operations", "HR", "IT"]

# ---------------------------------------------------------------------------
# Priority matrix: Impact x Urgency -> Priority
#   Impact  = how much of the business is affected (one person ... whole company)
#   Urgency = how quickly it needs fixing (can wait ... work has stopped)
# ---------------------------------------------------------------------------
PRIORITY_MATRIX = {
    ("High", "High"): "P1",   ("High", "Medium"): "P2",   ("High", "Low"): "P3",
    ("Medium", "High"): "P2", ("Medium", "Medium"): "P3", ("Medium", "Low"): "P4",
    ("Low", "High"): "P3",    ("Low", "Medium"): "P4",    ("Low", "Low"): "P4",
}

# Target resolution time (the SLA) in hours for each priority.
SLA_HOURS = {"P1": 4, "P2": 8, "P3": 24, "P4": 72}

# When less than this share of the time is left, the ticket is "At risk".
AT_RISK_SHARE = 0.25


def get_priority(impact, urgency):
    """Look up the priority for an impact + urgency pair in the matrix."""
    return PRIORITY_MATRIX[(impact, urgency)]


def priority_matrix_table():
    """The matrix as a small table, so users can see how priority is worked out."""
    rows = []
    for impact in IMPACT_LEVELS:
        row = {"Impact ↓  /  Urgency →": impact}
        for urgency in URGENCY_LEVELS:
            row[urgency] = get_priority(impact, urgency)
        rows.append(row)
    return pd.DataFrame(rows)


def sla_table():
    """Priority -> target hours, as a small table."""
    return pd.DataFrame(
        {"Priority": list(SLA_HOURS), "Target resolution (hours)": list(SLA_HOURS.values())}
    )


# ---------------------------------------------------------------------------
# SLA checking
# ---------------------------------------------------------------------------
def sla_status(created_at, due_at, status, resolved_at, current_time):
    """
    Return one word describing the ticket against its target:
      Met       - resolved before the due time
      Breached  - resolved late, OR still open and already past the due time
      At risk   - still open and less than 25% of the allowed time is left
      On track  - still open with plenty of time left
    """
    if status == "Resolved":
        return "Met" if resolved_at <= due_at else "Breached"

    if current_time > due_at:
        return "Breached"

    time_allowed = due_at - created_at
    time_left = due_at - current_time
    if time_left < time_allowed * AT_RISK_SHARE:
        return "At risk"
    return "On track"


def add_sla_columns(tickets, current_time):
    """
    Take the tickets table and add 3 calculated columns:
      due_at      - created time + target hours for its priority
      sla         - Met / Breached / At risk / On track
      hours_left  - hours until due (negative = overdue); empty for resolved tickets
    These are calculated each time instead of stored, so they are always up to date.
    """
    df = tickets.copy()
    target_hours = df["priority"].map(SLA_HOURS)
    df["due_at"] = df["created_at"] + pd.to_timedelta(target_hours, unit="h")

    df["sla"] = [
        sla_status(row.created_at, row.due_at, row.status, row.resolved_at, current_time)
        for row in df.itertuples()
    ]

    hours_left = (df["due_at"] - current_time).dt.total_seconds() / 3600
    df["hours_left"] = hours_left.round(1).where(df["status"] != "Resolved")
    return df


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
def check_asset(status, assigned_to):
    """
    Simple data-quality rule for the asset register.
    Returns an error message, or None if everything is fine.
    """
    if status == "In use" and not assigned_to:
        return "An asset that is 'In use' must be assigned to someone."
    if status != "In use" and assigned_to:
        return f"An asset that is '{status}' should not be assigned to anyone."
    return None


# ---------------------------------------------------------------------------
# Onboarding / offboarding checklist templates: (area, task)
# ---------------------------------------------------------------------------
ONBOARDING_TASKS = [
    ("Accounts", "Create Microsoft 365 / Active Directory account"),
    ("Accounts", "Set up multi-factor authentication (MFA)"),
    ("Accounts", "Add to department email groups and Teams channels"),
    ("Equipment", "Prepare and assign laptop"),
    ("Equipment", "Assign mobile phone (if role needs one)"),
    ("Access", "Grant department shared drive / SharePoint access"),
    ("Access", "Assign software licences for the role"),
    ("Access", "Issue building access card"),
    ("Welcome", "Send IT welcome guide and first-day login details"),
]

OFFBOARDING_TASKS = [
    ("Accounts", "Disable user account at end of last day"),
    ("Accounts", "Convert mailbox to shared mailbox / set auto-reply"),
    ("Access", "Remove group memberships and shared drive access"),
    ("Access", "Deactivate building access card"),
    ("Access", "Reclaim software licences"),
    # One "Return ..." task per asset the leaver holds is added automatically.
]
