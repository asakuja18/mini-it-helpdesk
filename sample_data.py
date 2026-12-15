"""
sample_data.py
--------------
Fills the database with FAKE but realistic data.

Free hosting (Streamlit Community Cloud) can wipe the database file whenever the app
restarts or goes to sleep, so the app calls load_sample_data() at start-up when the
database is empty. Ticket times are set relative to "now", so whenever a recruiter
opens the app there is a realistic mix of on-track, at-risk and breached tickets.
"""

import random
from datetime import timedelta

import database as db
import helpdesk_rules as rules

STAFF = [
    ("Olivia Brown", "Finance", "Accountant"),
    ("James Taylor", "Finance", "Finance Manager"),
    ("Aisha Khan", "Sales", "Account Executive"),
    ("Noah Williams", "Sales", "Sales Manager"),
    ("Chloe Martin", "Sales", "Account Executive"),
    ("Ethan Lee", "Marketing", "Marketing Coordinator"),
    ("Grace Kelly", "Marketing", "Content Specialist"),
    ("Lucas Rossi", "Operations", "Operations Lead"),
    ("Mia Thompson", "Operations", "Logistics Officer"),
    ("Daniel Park", "Operations", "Warehouse Supervisor"),
    ("Hannah White", "HR", "HR Advisor"),
    ("Ryan Murphy", "HR", "People & Culture Manager"),
    ("Zara Ahmed", "IT", "Systems Administrator"),
    ("Ben Clarke", "Finance", "Payroll Officer"),
    ("Isla Walker", "Marketing", "Graphic Designer"),
]

# (title, category, description)
TICKET_TEMPLATES = [
    ("Cannot log in after password change", "Account & access",
     "Laptop says 'incorrect password' since changing it this morning."),
    ("Outlook not receiving new emails", "Email", "Inbox has not updated since 9am."),
    ("Printer on Level 2 jammed", "Printer", "Paper jam error, team cannot print invoices."),
    ("VPN keeps disconnecting", "Network", "VPN drops every 5-10 minutes when working from home."),
    ("Need Adobe Acrobat Pro licence", "Software", "Need to edit and sign PDF contracts."),
    ("Laptop screen flickering", "Hardware", "Screen flickers when the lid is moved."),
    ("Xero not loading for finance team", "Software", "Whole team gets a loading error in Xero."),
    ("Request for second monitor", "Hardware", "Would like a second screen for reporting work."),
    ("Suspicious email with link", "Security", "Got an email asking to 'verify my account'. Did not click."),
    ("Teams calls dropping", "Network", "Calls drop after a few minutes in the meeting room."),
    ("Access to Operations shared drive", "Account & access", "New project needs access to the Ops folder."),
    ("Not receiving MFA codes on phone", "Account & access", "Authenticator app stopped sending codes."),
    ("Wi-Fi slow in boardroom", "Network", "Video calls freeze in the boardroom."),
    ("Excel crashes opening large file", "Software", "Excel closes when opening the monthly sales report."),
    ("Keyboard keys not working", "Hardware", "Some keys on laptop keyboard do not respond."),
]


def load_sample_data():
    """Wipe everything and load a fresh set of demo data."""
    db.drop_tables()
    db.create_tables()

    rng = random.Random(47)  # fixed 'seed' = the same fake data every time
    now = rules.now()

    # --- Staff ---
    for name, dept, title in STAFF:
        db.add_staff(name, dept, title)
    names = [s[0] for s in STAFF]

    # --- Tickets ---
    technicians = rules.TECHNICIANS[1:]  # everyone except "Unassigned"
    for _ in range(32):
        title, category, description = rng.choice(TICKET_TEMPLATES)
        impact = rng.choices(rules.IMPACT_LEVELS, weights=[2, 4, 4])[0]
        urgency = rng.choices(rules.URGENCY_LEVELS, weights=[2, 4, 4])[0]
        priority = rules.get_priority(impact, urgency)
        status = rng.choices(rules.TICKET_STATUSES, weights=[2, 3, 2, 5])[0]

        if status == "Resolved":
            created_at = now - timedelta(hours=rng.uniform(6, 240))
            # Most fixed in time, some late (so the SLA % is realistic).
            hours_taken = rules.SLA_HOURS[priority] * rng.uniform(0.2, 1.4)
            resolved_at = min(created_at + timedelta(hours=hours_taken), now)
        else:
            created_at = now - timedelta(hours=rng.uniform(0.5, 60))
            resolved_at = None

        assigned = "Unassigned" if status == "New" and rng.random() < 0.6 else rng.choice(technicians)
        db.add_ticket(title, description, rng.choice(names), category, impact, urgency,
                      assigned_to=assigned, status=status,
                      created_at=created_at.replace(microsecond=0),
                      resolved_at=resolved_at.replace(microsecond=0) if resolved_at else None)

    # One fixed P1 so the demo always shows a major incident in progress.
    db.add_ticket("Xero down for the whole finance team", "Nobody in Finance can log in. Payroll run is today.",
                  "James Taylor", "Software", "High", "High", assigned_to="Mei Chen",
                  status="In Progress", created_at=(now - timedelta(hours=3, minutes=15)).replace(microsecond=0))

    # --- Assets ---
    def purchase_date(min_years, max_years):
        return (now - timedelta(days=rng.randint(int(min_years * 365), int(max_years * 365)))).date()

    laptop_models = ["Dell Latitude 5440", "Lenovo ThinkPad T14", "HP EliteBook 840", "MacBook Air M2"]
    for name in names[:12]:
        db.add_asset("Laptop", rng.choice(laptop_models), name, "In use", purchase_date(0.3, 4))
    db.add_asset("Laptop", "Dell Latitude 5440", None, "In stock", purchase_date(0.1, 0.5))
    db.add_asset("Laptop", "Lenovo ThinkPad T14", None, "In stock", purchase_date(0.1, 0.5))
    db.add_asset("Laptop", "HP EliteBook 840", None, "Repair", purchase_date(2, 3))
    db.add_asset("Laptop", "HP EliteBook 830", None, "Retired", purchase_date(5, 6))

    phone_models = ["iPhone 15", "iPhone 14", "Samsung Galaxy S23"]
    for name in rng.sample(names, 7):
        db.add_asset("Phone", rng.choice(phone_models), name, "In use", purchase_date(0.2, 3))
    db.add_asset("Phone", "iPhone 15", None, "In stock", purchase_date(0.1, 0.3))
    db.add_asset("Phone", "iPhone 12", None, "Repair", purchase_date(3, 4))

    licence_products = ["Microsoft 365 Business Premium", "Adobe Acrobat Pro", "Xero Standard", "Zoom Pro"]
    for name in rng.sample(names, 9):
        db.add_asset("Licence", rng.choice(licence_products), name, "In use", purchase_date(0.1, 1))
    db.add_asset("Licence", "Adobe Acrobat Pro", None, "In stock", purchase_date(0.1, 1))
    db.add_asset("Licence", "Microsoft 365 Business Premium", None, "In stock", purchase_date(0.1, 1))

    # --- Checklists: two starters and one leaver, partly done ---
    db.add_staff("Sophie Nguyen", "Sales", "Account Executive")
    first = db.create_checklist("Sophie Nguyen", "Onboarding", "Sales", now + timedelta(days=3))

    db.add_staff("Liam Patel", "Finance", "Graduate Accountant")
    second = db.create_checklist("Liam Patel", "Onboarding", "Finance", now - timedelta(days=1))

    leaver = names[2]  # Aisha Khan
    third = db.create_checklist(leaver, "Offboarding", "Sales", now + timedelta(days=5))

    for checklist_id, how_many_done in [(first, 2), (second, 7), (third, 2)]:
        tasks = db.get_tasks(checklist_id)
        normal_tasks = tasks[tasks["asset_id"].isna()]  # don't auto-return assets
        for task_id in normal_tasks["id"][:how_many_done]:
            db.set_task_done(int(task_id), True)
