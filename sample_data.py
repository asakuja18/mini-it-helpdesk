"""
sample_data.py
--------------
Fills the database with FAKE but realistic data, including a history of
notes and status changes, so every ticket and asset has a story to click into.

Free hosting (Streamlit Community Cloud) can wipe the database file whenever the
app restarts or goes to sleep, so the app calls load_sample_data() at start-up
when the database is empty. All times are set relative to "now", so whenever a
recruiter opens the app there is a realistic mix of on-track, at-risk and
breached tickets.
"""

import random
from datetime import timedelta

import database as db
import helpdesk_rules as rules

STAFF = [
    ("Olivia Brown", "Finance", "Accountant"),
    ("James Taylor", "Finance", "Finance Manager"),
    ("Ben Clarke", "Finance", "Payroll Officer"),
    ("Aisha Khan", "Sales", "Account Executive"),
    ("Noah Williams", "Sales", "Sales Manager"),
    ("Chloe Martin", "Sales", "Account Executive"),
    ("Arjun Mehta", "Sales", "Business Development Rep"),
    ("Ethan Lee", "Marketing", "Marketing Coordinator"),
    ("Grace Kelly", "Marketing", "Content Specialist"),
    ("Isla Walker", "Marketing", "Graphic Designer"),
    ("Lucas Rossi", "Operations", "Operations Lead"),
    ("Mia Thompson", "Operations", "Logistics Officer"),
    ("Daniel Park", "Operations", "Warehouse Supervisor"),
    ("Sarah Jones", "Operations", "Fleet Coordinator"),
    ("Hannah White", "HR", "HR Advisor"),
    ("Ryan Murphy", "HR", "People & Culture Manager"),
    ("Zara Ahmed", "IT", "Systems Administrator"),
    ("Kenji Sato", "IT", "Network Engineer"),
]

# (title, category, description, impact, urgency)
TICKET_TEMPLATES = [
    ("Cannot log in after password change", "Account & access",
     "Laptop says 'incorrect password' since I changed it this morning.", "Low", "High"),
    ("Outlook not receiving new emails", "Email",
     "Inbox has not updated since 9am. Sent items still work.", "Low", "Medium"),
    ("Printer on Level 2 jammed", "Printer",
     "Paper jam error on the Level 2 printer. Team can't print invoices.", "Medium", "Medium"),
    ("VPN keeps disconnecting", "Network",
     "VPN drops every 5-10 minutes when working from home.", "Low", "Medium"),
    ("Need Adobe Acrobat Pro licence", "Software",
     "Need to edit and sign PDF contracts for new clients.", "Low", "Low"),
    ("Laptop screen flickering", "Hardware",
     "Screen flickers when the lid is moved. Started yesterday.", "Low", "Medium"),
    ("Request for second monitor", "Hardware",
     "Would like a second screen for month-end reporting.", "Low", "Low"),
    ("Suspicious email with link", "Security",
     "Got an email asking me to 'verify my Microsoft account'. Did not click.", "Medium", "High"),
    ("Teams calls dropping in boardroom", "Network",
     "Calls drop after a few minutes in the boardroom.", "Medium", "Medium"),
    ("Access to Operations shared drive", "Account & access",
     "New project needs access to the Operations folder.", "Low", "Medium"),
    ("Not receiving MFA codes on phone", "Account & access",
     "Authenticator app stopped prompting. Can't sign in to email.", "Low", "High"),
    ("Wi-Fi slow on Level 3", "Network",
     "Video calls freeze and websites load slowly on Level 3.", "Medium", "Medium"),
    ("Excel crashes opening large file", "Software",
     "Excel closes when opening the monthly sales report.", "Low", "Medium"),
    ("Keyboard keys not working", "Hardware",
     "Some keys on my laptop keyboard don't respond.", "Low", "Medium"),
    ("Shared mailbox missing in Outlook", "Email",
     "The sales@ shared mailbox disappeared from Outlook.", "Medium", "Medium"),
    ("CRM very slow for whole sales team", "Software",
     "Every page in the CRM takes 20+ seconds to load.", "High", "Medium"),
]

WORK_NOTES = [
    "Called the user and reproduced the issue.",
    "Remote session completed, checking logs now.",
    "Asked the user to restart and test again.",
    "Checked with the vendor's status page, no known outage.",
    "Escalated to the network team for a second look.",
]
WAITING_NOTES = [
    "Waiting on the user to confirm a time for a remote session.",
    "Waiting on a replacement part from the supplier.",
    "Waiting on manager approval for the licence cost.",
]
RESOLUTION_NOTES = [
    "Fixed and confirmed with the user. Closing ticket.",
    "Cleared cached credentials and re-synced the account. User confirmed it works.",
    "Replaced the faulty part. Tested OK.",
    "Updated the app to the latest version, issue no longer occurs.",
    "Access granted and confirmed with the user's manager.",
]


def load_sample_data():
    """Wipe everything and load a fresh set of demo data."""
    db.drop_tables()
    db.create_tables()

    rng = random.Random(47)  # fixed 'seed' = the same fake data every time
    now = rules.now()
    agents = rules.AGENTS

    # --- Staff ---
    for name, dept, title in STAFF:
        db.add_staff(name, dept, title, at=now - timedelta(days=rng.randint(200, 900)))
    names = [s[0] for s in STAFF]

    # --- Tickets with a realistic history ---
    for _ in range(45):
        title, category, description, impact, urgency = rng.choice(TICKET_TEMPLATES)
        # Small random tweak so not every copy of a template has the same priority.
        if rng.random() < 0.3:
            impact = rng.choice(rules.IMPACT_LEVELS[1:])
        priority = rules.get_priority(impact, urgency)
        status = rng.choices(rules.TICKET_STATUSES, weights=[2, 3, 2, 6])[0]
        target = rules.SLA_HOURS[priority]

        if status == "Resolved":
            created_at = now - timedelta(hours=rng.uniform(6, 24 * 9))
            hours_taken = target * rng.uniform(0.2, 1.35)  # most in time, some late
            end = min(created_at + timedelta(hours=hours_taken), now - timedelta(minutes=10))
        else:
            created_at = now - timedelta(hours=rng.uniform(0.3, target * 1.6))
            end = now
        created_at = created_at.replace(microsecond=0)

        ticket_id = db.add_ticket(title, description, rng.choice(names), category, impact, urgency,
                                  created_at=created_at)
        if status == "New" and rng.random() < 0.6:
            continue  # brand new and not picked up yet

        # Walk the ticket through its life, writing history as we go.
        tech = rng.choice(agents)
        step = (end - created_at) / 4
        t = created_at + step * 0.5
        db.update_ticket(ticket_id, tech, at=t, assigned_to=tech)
        if status == "New":
            continue
        db.update_ticket(ticket_id, tech, at=t + step * 0.2, status="In Progress")
        db.add_ticket_note(ticket_id, tech, rng.choice(WORK_NOTES), at=t + step)
        if status in ("Waiting", "Resolved") and rng.random() < 0.6:
            db.update_ticket(ticket_id, tech, at=t + step * 1.5, status="Waiting")
            db.add_ticket_note(ticket_id, tech, rng.choice(WAITING_NOTES), at=t + step * 1.5)
            if status == "Resolved":
                db.update_ticket(ticket_id, tech, at=t + step * 2.5, status="In Progress")
        if status == "Resolved":
            db.add_ticket_note(ticket_id, tech, rng.choice(RESOLUTION_NOTES), kind="resolution", at=end)
            db.update_ticket(ticket_id, tech, at=end, status="Resolved")

    # One fixed P1 so the demo always shows a major incident in progress.
    p1_start = now - timedelta(hours=3, minutes=15)
    p1 = db.add_ticket("Xero down for the whole finance team",
                       "Nobody in Finance can log in to Xero. Payroll has to run today.",
                       "James Taylor", "Software", "High", "High", created_at=p1_start)
    db.update_ticket(p1, "Mei Chen", at=p1_start + timedelta(minutes=4), assigned_to="Mei Chen")
    db.update_ticket(p1, "Mei Chen", at=p1_start + timedelta(minutes=5), status="In Progress")
    db.add_ticket_note(p1, "Mei Chen", "Confirmed: all Finance users affected. Raised a P1 with Xero support.",
                       at=p1_start + timedelta(minutes=20))
    db.add_ticket_note(p1, "Mei Chen", "Xero reports an SSO issue on their side. Next update in 1 hour.",
                       at=p1_start + timedelta(hours=2))

    # --- Assets ---
    def bought(min_years, max_years):
        return (now - timedelta(days=rng.randint(int(min_years * 365), int(max_years * 365)))).date()

    def serial():
        return "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(10))

    def add(asset_type, model, holder, status, purchased):
        db.add_asset(asset_type, model, holder, status, purchased, serial(), actor="Zara Ahmed",
                     at=now - timedelta(days=(now.date() - purchased).days))

    laptop_models = ["Dell Latitude 5440", "Lenovo ThinkPad T14", "HP EliteBook 840", "MacBook Air M2"]
    for name in names:
        add("Laptop", rng.choice(laptop_models), name, "In use", bought(0.3, 4.5))
    add("Laptop", "Dell Latitude 5440", None, "In stock", bought(0.1, 0.4))
    add("Laptop", "Lenovo ThinkPad T14", None, "In stock", bought(0.1, 0.4))
    add("Laptop", "HP EliteBook 840", None, "Repair", bought(2, 3))
    add("Laptop", "HP EliteBook 830", None, "Retired", bought(5, 6))

    phone_models = ["iPhone 15", "iPhone 14", "Samsung Galaxy S23"]
    for name in rng.sample(names, 10):
        add("Phone", rng.choice(phone_models), name, "In use", bought(0.2, 3))
    add("Phone", "iPhone 15", None, "In stock", bought(0.1, 0.3))
    add("Phone", "iPhone 12", None, "Repair", bought(3, 4))

    licence_products = ["Microsoft 365 Business Premium", "Adobe Acrobat Pro", "Xero Standard", "Zoom Pro"]
    for name in rng.sample(names, 12):
        add("Licence", rng.choice(licence_products), name, "In use", bought(0.1, 1))
    add("Licence", "Adobe Acrobat Pro", None, "In stock", bought(0.1, 1))
    add("Licence", "Microsoft 365 Business Premium", None, "In stock", bought(0.1, 1))

    # --- Checklists: two starters and one leaver, partly done ---
    db.add_staff("Sophie Nguyen", "Sales", "Account Executive", actor="Hannah White", at=now - timedelta(days=4))
    first = db.create_checklist("Sophie Nguyen", "Onboarding", "Sales", now + timedelta(days=3),
                                actor="Hannah White", at=now - timedelta(days=4))

    db.add_staff("Liam Patel", "Finance", "Graduate Accountant", actor="Hannah White", at=now - timedelta(days=8))
    second = db.create_checklist("Liam Patel", "Onboarding", "Finance", now - timedelta(days=1),
                                 actor="Hannah White", at=now - timedelta(days=8))

    third = db.create_checklist("Aisha Khan", "Offboarding", "Sales", now + timedelta(days=5),
                                actor="Ryan Murphy", at=now - timedelta(days=2))

    for checklist_id, how_many_done in [(first, 2), (second, 7), (third, 2)]:
        tasks = db.get_tasks(checklist_id)
        normal_tasks = tasks[tasks["asset_id"].isna()]  # don't auto-return assets
        for i, task_id in enumerate(normal_tasks["id"][:how_many_done]):
            db.set_task_done(int(task_id), True, actor=rng.choice(agents),
                             at=now - timedelta(hours=30 - i * 3))
