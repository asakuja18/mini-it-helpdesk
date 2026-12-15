"""
helpdesk_rules.py
-----------------
The "business rules" of the service desk, kept separate from the screens and the database.

Why a separate file? If the business changes a rule (for example P2 incidents must be
fixed in 6 hours instead of 8), you change it in ONE place and the whole app follows.
This is the same idea as ServiceNow keeping SLA definitions, assignment rules,
state models and approval rules as configuration instead of hard-coding them in screens.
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
# Record numbers, ServiceNow style: INC0010001, PRB0010001, CHG0010001 ...
# ---------------------------------------------------------------------------
NUMBER_OFFSET = 10000
PREFIXES = {
    "incident": "INC", "problem": "PRB", "change": "CHG", "request": "REQ",
    "ritm": "RITM", "task": "SCTASK", "kb": "KB",
}


def number(kind, record_id):
    return f"{PREFIXES[kind]}{NUMBER_OFFSET + int(record_id):07d}"


def parse_number(text):
    """'inc0010007' -> ('incident', 7). Returns None if it isn't a record number."""
    text = text.strip().upper()
    for kind, prefix in sorted(PREFIXES.items(), key=lambda kv: -len(kv[1])):
        digits = text[len(prefix):]
        if text.startswith(prefix) and digits.isdigit():
            record_id = int(digits) - NUMBER_OFFSET
            return (kind, record_id) if record_id > 0 else None
    return None


# ---------------------------------------------------------------------------
# People, roles and assignment groups
# ---------------------------------------------------------------------------
AGENTS = ["Ankit Sakuja", "Priya Sharma", "Jack Wilson", "Mei Chen", "Tom O'Brien", "Zara Ahmed", "Kenji Sato"]
TECHNICIANS = ["Unassigned"] + AGENTS
ADMINS = ["Ankit Sakuja"]

DEPARTMENTS = ["Finance", "Sales", "Marketing", "Operations", "HR", "IT"]
DEPARTMENT_MANAGERS = {
    "Finance": "James Taylor", "Sales": "Noah Williams", "Marketing": "Sofia Garcia",
    "Operations": "Lucas Rossi", "HR": "Ryan Murphy", "IT": "Zara Ahmed",
}

# Starting set of assignment groups (admins can change members in the Admin console).
GROUPS = {
    "Service Desk": ("Ankit Sakuja", ["Ankit Sakuja", "Priya Sharma", "Jack Wilson"]),
    "Desktop Support": ("Jack Wilson", ["Jack Wilson", "Priya Sharma"]),
    "Network": ("Kenji Sato", ["Kenji Sato", "Tom O'Brien"]),
    "Applications": ("Mei Chen", ["Mei Chen", "Ankit Sakuja"]),
    "Infrastructure": ("Zara Ahmed", ["Zara Ahmed", "Mei Chen"]),
    "Security": ("Tom O'Brien", ["Tom O'Brien", "Zara Ahmed"]),
}
GROUP_NAMES = list(GROUPS)

ROLE_INFO = {
    "admin": "System administrator: everything, plus the Admin console",
    "itil": "IT agent (ITIL role): works incidents, problems, changes and requests",
    "approver": "Approver: approves requests for their team or changes on the CAB",
    "employee": "Employee: uses the self-service portal",
}

CHANGE_MANAGER = "Zara Ahmed"
CAB_MEMBERS = ["Zara Ahmed", "Kenji Sato", "Lucas Rossi"]      # Change Advisory Board
ECAB_MEMBERS = ["Zara Ahmed"]                                 # Emergency CAB
MAJOR_INCIDENT_MANAGER = "Mei Chen"


def roles_for(name):
    roles = ["employee"]
    if name in AGENTS:
        roles.append("itil")
    if name in DEPARTMENT_MANAGERS.values() or name in CAB_MEMBERS:
        roles.append("approver")
    if name in ADMINS:
        roles.append("admin")
    return roles


# ---------------------------------------------------------------------------
# Incident
# ---------------------------------------------------------------------------
IMPACT_LEVELS = ["High", "Medium", "Low"]
URGENCY_LEVELS = ["High", "Medium", "Low"]
PRIORITIES = ["P1", "P2", "P3", "P4"]
TICKET_STATUSES = ["New", "In Progress", "On Hold", "Resolved", "Closed", "Canceled"]
OPEN_STATUSES = ["New", "In Progress", "On Hold"]
DONE_STATUSES = ["Resolved", "Closed", "Canceled"]
HOLD_REASONS = ["Awaiting caller", "Awaiting vendor", "Awaiting change", "Awaiting problem"]
CHANNELS = ["Self-service portal", "Phone", "Email", "Walk-in", "Monitoring alert"]
CLOSE_CODES = ["Solved (permanently)", "Solved (workaround)", "Not solved (not reproducible)",
               "Resolved by caller", "Duplicate"]
TICKET_CATEGORIES = ["Hardware", "Software", "Network", "Account & access", "Email", "Printer", "Security"]

# Assignment rules: which group gets an incident of each category.
CATEGORY_GROUP = {
    "Hardware": "Desktop Support", "Printer": "Desktop Support", "Network": "Network",
    "Software": "Applications", "Email": "Applications", "Account & access": "Service Desk",
    "Security": "Security",
}

AUTO_CLOSE_HOURS = 72  # resolved incidents close themselves after 3 days

# Priority matrix: Impact x Urgency -> Priority
PRIORITY_MATRIX = {
    ("High", "High"): "P1",   ("High", "Medium"): "P2",   ("High", "Low"): "P3",
    ("Medium", "High"): "P2", ("Medium", "Medium"): "P3", ("Medium", "Low"): "P4",
    ("Low", "High"): "P3",    ("Low", "Medium"): "P4",    ("Low", "Low"): "P4",
}

# Default SLA definitions (stored in the database so the admin can edit them).
#   response   = minutes until someone picks it up (assigned or work started)
#   resolution = hours until it is resolved
DEFAULT_SLAS = {"P1": (15, 4), "P2": (30, 8), "P3": (240, 24), "P4": (480, 72)}
SLA_HOURS = {p: v[1] for p, v in DEFAULT_SLAS.items()}  # replaced from the database at run time
AT_RISK_SHARE = 0.25

MAJOR_STATES = ["", "Proposed", "Accepted", "Resolved", "PIR complete"]
MAJOR_PLAYBOOK = [
    "Confirm scope and business impact",
    "Open the bridge call and invite resolver groups",
    "Send first stakeholder update",
    "Link related incidents as children",
    "Check recent changes on affected services",
    "Apply workaround or fix",
    "Confirm service restored with business owners",
    "Complete the post-incident review (PIR)",
]
COMMS_INTERVAL_MINUTES = 60
MAJOR_STAKEHOLDERS = ["James Taylor", "Noah Williams", "Lucas Rossi", "Ryan Murphy", "Zara Ahmed"]


def get_priority(impact, urgency):
    return PRIORITY_MATRIX[(impact, urgency)]


def priority_matrix_table():
    rows = []
    for impact in IMPACT_LEVELS:
        row = {"Impact ↓  /  Urgency →": impact}
        for urgency in URGENCY_LEVELS:
            row[urgency] = get_priority(impact, urgency)
        rows.append(row)
    return pd.DataFrame(rows)


def sla_table():
    return pd.DataFrame({"Priority": list(SLA_HOURS), "Target resolution (hours)": list(SLA_HOURS.values())})


def set_sla_hours(definitions):
    """Load the SLA definitions from the database into the rule set."""
    SLA_HOURS.clear()
    SLA_HOURS.update({r.priority: float(r.resolution_hours) for r in definitions.itertuples()})


# ---------------------------------------------------------------------------
# SLA checking
# ---------------------------------------------------------------------------
def sla_status(created_at, due_at, status, resolved_at, current_time):
    """
      Met       - resolved before the due time
      Breached  - resolved late, OR still open and already past the due time
      At risk   - still open and less than 25% of the allowed time is left
      On track  - still open with plenty of time left
    """
    if status in DONE_STATUSES:
        if pd.isna(resolved_at):
            return "Met"
        return "Met" if resolved_at <= due_at else "Breached"
    if current_time > due_at:
        return "Breached"
    if (due_at - current_time) < (due_at - created_at) * AT_RISK_SHARE:
        return "At risk"
    return "On track"


def add_sla_columns(tickets, current_time, response_minutes=None):
    """
    Add calculated columns: due_at, sla, hours_left, sla_used_pct,
    plus the response SLA (response_due, response_sla).
    Calculated every time instead of stored, so they are always up to date.
    """
    df = tickets.copy()
    target_hours = df["priority"].map(SLA_HOURS)
    df["due_at"] = df["created_at"] + pd.to_timedelta(target_hours, unit="h")
    df["sla"] = [sla_status(r.created_at, r.due_at, r.status, r.resolved_at, current_time)
                 for r in df.itertuples()]
    hours_left = (df["due_at"] - current_time).dt.total_seconds() / 3600
    df["hours_left"] = hours_left.where(df["status"].isin(OPEN_STATUSES))
    end_time = df["resolved_at"].fillna(pd.Timestamp(current_time))
    hours_used = (end_time - df["created_at"]).dt.total_seconds() / 3600
    df["sla_used_pct"] = (hours_used / target_hours * 100).round(0)

    response_minutes = response_minutes or {p: v[0] for p, v in DEFAULT_SLAS.items()}
    df["response_due"] = df["created_at"] + pd.to_timedelta(df["priority"].map(response_minutes), unit="m")
    responded = df["first_response_at"] if "first_response_at" in df else pd.Series(pd.NaT, index=df.index)
    df["response_sla"] = [
        ("Met" if r <= d else "Breached") if pd.notna(r) else ("Breached" if current_time > d else "Pending")
        for r, d in zip(responded, df["response_due"])
    ]
    return df


def format_hours(hours):
    """Turn 26.5 into '1d 2h', -3.2 into 'Overdue 3h 12m'."""
    if hours is None or pd.isna(hours):
        return "—"
    overdue = hours < 0
    minutes = max(int(abs(hours) * 60), 1)
    days, minutes = divmod(minutes, 24 * 60)
    hrs, mins = divmod(minutes, 60)
    text = f"{days}d {hrs}h" if days else f"{hrs}h {mins}m" if hrs else f"{mins}m"
    return f"Overdue {text}" if overdue else text


# ---------------------------------------------------------------------------
# Problem
# ---------------------------------------------------------------------------
PROBLEM_STATES = ["New", "Assess", "Root Cause Analysis", "Fix in Progress", "Resolved", "Closed"]
PROBLEM_OPEN = PROBLEM_STATES[:4]

# ---------------------------------------------------------------------------
# Change
# ---------------------------------------------------------------------------
CHANGE_TYPES = ["Normal", "Standard", "Emergency"]
CHANGE_FLOW = {
    "Normal": ["New", "Assess", "Authorize", "Scheduled", "Implement", "Review", "Closed"],
    "Standard": ["New", "Scheduled", "Implement", "Review", "Closed"],
    "Emergency": ["New", "Authorize", "Scheduled", "Implement", "Review", "Closed"],
}
CHANGE_STATES = ["New", "Assess", "Authorize", "Scheduled", "Implement", "Review", "Closed", "Canceled"]
CHANGE_OPEN = ["New", "Assess", "Authorize", "Scheduled", "Implement", "Review"]
CHANGE_CLOSE_CODES = ["Successful", "Successful with issues", "Unsuccessful"]
RISK_LEVELS = ["Low", "Moderate", "High"]

# Risk assessment questions: (question, points if "Yes")
RISK_QUESTIONS = [
    ("Does it affect a business-critical service?", 3),
    ("Will users notice an outage during the change?", 2),
    ("Is this the first time this change has been done here?", 2),
    ("Is there NO tested back-out plan?", 3),
    ("Does it touch security, identity or the network core?", 2),
]


def risk_from_score(score):
    return "High" if score >= 6 else "Moderate" if score >= 3 else "Low"


def next_change_state(change_type, state):
    flow = CHANGE_FLOW[change_type]
    if state not in flow or state == flow[-1]:
        return None
    return flow[flow.index(state) + 1]


def blackout_reason(start, end):
    """Change freeze windows. Returns the reason if [start, end] overlaps one."""
    day = start.replace(hour=0, minute=0, second=0)
    while day <= end:
        if day.day >= 28 or day.day == 1:
            return "Month-end finance close (28th to 1st): changes to finance systems are frozen"
        if (day.month == 12 and day.day >= 22) or (day.month == 1 and day.day <= 2):
            return "Christmas change freeze (22 Dec to 2 Jan)"
        day += timedelta(days=1)
    return None


STANDARD_CHANGES = [
    {"name": "Monthly Windows server patching", "group": "Infrastructure", "ci": "File server FS01",
     "hours": 2, "plan": "Install approved patches via WSUS, reboot, check services.",
     "backout": "Uninstall the patch from Programs and Features and reboot.",
     "test": "Open a shared file and confirm the backup job runs."},
    {"name": "Renew SSL certificate", "group": "Infrastructure", "ci": "Company website",
     "hours": 1, "plan": "Generate CSR, install the new certificate, bind in IIS.",
     "backout": "Rebind the previous certificate (valid for 14 more days).",
     "test": "Browse to the site and check the certificate date."},
    {"name": "Restart print spooler on print server", "group": "Desktop Support", "ci": "Print server PS01",
     "hours": 0.5, "plan": "Stop the spooler, clear the queue folder, start the spooler.",
     "backout": "None needed (service restart).", "test": "Print a test page on each floor."},
    {"name": "Add firewall rule from approved list", "group": "Network", "ci": "Firewall FW01",
     "hours": 1, "plan": "Add the rule from the approved rule request and save the config.",
     "backout": "Delete the rule and restore the saved config.",
     "test": "Test the connection the rule was added for."},
]

# ---------------------------------------------------------------------------
# Service catalog
#   variables: (label, type, options)   type = select / text / date / checkbox
#   tasks: fulfilment steps, run one after another: (task, group)
# ---------------------------------------------------------------------------
CATALOG = [
    {"name": "New laptop", "category": "Hardware", "icon": "💻", "price": 1800, "days": 5, "approval": True,
     "description": "A standard business laptop, imaged and ready to use.",
     "variables": [("Model", "select", ["Dell Latitude 5440", "Lenovo ThinkPad T14", "MacBook Air M2"]),
                   ("Reason", "select", ["New starter", "Replacement (faulty)", "Replacement (old)", "Additional device"]),
                   ("Notes for IT", "text", None)],
     "tasks": [("Image laptop and install standard software", "Desktop Support"),
               ("Deliver laptop and collect old device", "Desktop Support")],
     "creates_asset": ("Laptop", "Model")},
    {"name": "Mobile phone", "category": "Hardware", "icon": "📱", "price": 1200, "days": 4, "approval": True,
     "description": "Company phone with email, Teams and MFA set up.",
     "variables": [("Model", "select", ["iPhone 15", "Samsung Galaxy S23"]),
                   ("Keep existing number?", "checkbox", None)],
     "tasks": [("Order phone and SIM", "Desktop Support"), ("Enrol in Intune and hand over", "Desktop Support")],
     "creates_asset": ("Phone", "Model")},
    {"name": "Monitor, keyboard or headset", "category": "Hardware", "icon": "🖥️", "price": 250, "days": 2,
     "approval": False, "description": "Standard accessories from stock.",
     "variables": [("Item", "select", ["27\" monitor", "Wireless keyboard and mouse", "Jabra headset", "USB-C dock"]),
                   ("Desk location", "text", None)],
     "tasks": [("Pick from stock and deliver to desk", "Desktop Support")], "creates_asset": None},
    {"name": "Software licence", "category": "Software", "icon": "🔑", "price": 45, "days": 2, "approval": True,
     "description": "Licensed software assigned to your account (monthly cost).",
     "variables": [("Software", "select", ["Adobe Acrobat Pro", "Microsoft Visio", "Power BI Pro", "Zoom Pro"]),
                   ("Business reason", "text", None)],
     "tasks": [("Assign licence and install", "Service Desk")], "creates_asset": ("Licence", "Software")},
    {"name": "Shared drive or SharePoint access", "category": "Access", "icon": "📁", "price": 0, "days": 1,
     "approval": True, "description": "Access to a team folder or SharePoint site.",
     "variables": [("Folder or site", "select", ["Finance shared drive", "Sales SharePoint", "Operations shared drive",
                                                 "HR confidential", "Marketing assets"]),
                   ("Access level", "select", ["Read only", "Read and edit"])],
     "tasks": [("Add user to the access group", "Service Desk")], "creates_asset": None},
    {"name": "VPN access", "category": "Access", "icon": "🌐", "price": 0, "days": 1, "approval": True,
     "description": "Remote access to company systems from home.",
     "variables": [("Needed from", "date", None)],
     "tasks": [("Add to VPN group and send set-up guide", "Network")], "creates_asset": None},
    {"name": "Email distribution list or Teams channel", "category": "Collaboration", "icon": "✉️", "price": 0,
     "days": 1, "approval": False, "description": "A new list or channel for your team.",
     "variables": [("Type", "select", ["Distribution list", "Teams channel"]), ("Name", "text", None),
                   ("Members", "text", None)],
     "tasks": [("Create the list or channel", "Service Desk")], "creates_asset": None},
    {"name": "Guest Wi-Fi for a visitor", "category": "Collaboration", "icon": "📶", "price": 0, "days": 0,
     "approval": False, "description": "A temporary Wi-Fi code for a visitor.",
     "variables": [("Visitor name", "text", None), ("Visit date", "date", None)],
     "tasks": [("Create guest voucher and email it", "Network")], "creates_asset": None},
]
CATALOG_CATEGORIES = ["Hardware", "Software", "Access", "Collaboration"]
RITM_STATES = ["Waiting for approval", "Fulfilment", "Completed", "Rejected", "Cancelled"]
RITM_OPEN = ["Waiting for approval", "Fulfilment"]
TASK_STATES = ["Open", "Work in Progress", "Closed Complete", "Closed Skipped"]
TASK_OPEN = ["Open", "Work in Progress"]

# ---------------------------------------------------------------------------
# Knowledge
# ---------------------------------------------------------------------------
KB_STATES = ["Draft", "Review", "Published", "Retired"]
KB_CATEGORIES = ["How-to", "Troubleshooting", "Known error", "Policy"]

# ---------------------------------------------------------------------------
# CMDB
# ---------------------------------------------------------------------------
CI_CLASSES = ["Business service", "Application", "Server", "Database", "Network device", "Cloud service"]
CI_STATUSES = ["Operational", "Degraded", "Non-operational", "Retired"]
CI_RELATIONSHIPS = ["Depends on", "Runs on", "Hosted on", "Connects to"]
CI_ICONS = {"Business service": "🏢", "Application": "🧩", "Server": "🖥️", "Database": "🗄️",
            "Network device": "📡", "Cloud service": "☁️"}

# ---------------------------------------------------------------------------
# Colours and icons
# ---------------------------------------------------------------------------
HEX = {
    "red": "#DC2626", "orange": "#EA580C", "yellow": "#CA8A04", "blue": "#2563EB",
    "green": "#16A34A", "violet": "#7C3AED", "gray": "#64748B",
}
PRIORITY_COLOURS = {"P1": "red", "P2": "orange", "P3": "yellow", "P4": "blue"}
PRIORITY_ICONS = {"P1": "🔴", "P2": "🟠", "P3": "🟡", "P4": "🔵"}
STATUS_COLOURS = {"New": "blue", "In Progress": "violet", "On Hold": "orange", "Resolved": "green",
                  "Closed": "gray", "Canceled": "gray"}
SLA_COLOURS = {"Breached": "red", "At risk": "orange", "On track": "green", "Met": "green", "Pending": "blue"}
SLA_ICONS = {"Breached": "🔴", "At risk": "🟠", "On track": "🟢", "Met": "✅", "Pending": "⏳"}
STATE_COLOURS = {  # problems, changes, requests, tasks, knowledge, approvals
    "New": "blue", "Assess": "violet", "Root Cause Analysis": "violet", "Fix in Progress": "orange",
    "Resolved": "green", "Closed": "gray", "Authorize": "orange", "Scheduled": "blue", "Implement": "violet",
    "Review": "violet", "Canceled": "gray", "Waiting for approval": "orange", "Fulfilment": "violet",
    "Completed": "green", "Rejected": "red", "Cancelled": "gray", "Open": "blue", "Work in Progress": "violet",
    "Closed Complete": "green", "Closed Skipped": "gray", "Draft": "gray", "Published": "green",
    "Retired": "gray", "Requested": "orange", "Approved": "green", "Operational": "green", "Degraded": "orange",
    "Non-operational": "red", "Low": "green", "Moderate": "orange", "High": "red", "Proposed": "orange",
    "Accepted": "red", "PIR complete": "green",
}
ASSET_STATUS_COLOURS = {"In use": "green", "In stock": "blue", "Repair": "orange", "Retired": "gray"}
ASSET_STATUS_ICONS = {"In use": "🟢", "In stock": "🔵", "Repair": "🟠", "Retired": "⚪"}
ASSET_TYPE_ICONS = {"Laptop": "💻", "Phone": "📱", "Licence": "🔑"}

# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
ASSET_TYPES = ["Laptop", "Phone", "Licence"]
ASSET_STATUSES = ["In use", "In stock", "Repair", "Retired"]
ASSET_TAG_PREFIX = {"Laptop": "LAP", "Phone": "PHN", "Licence": "LIC"}
WARRANTY_YEARS = 3


def check_asset(status, assigned_to):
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
]
