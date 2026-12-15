"""
sample_data.py
--------------
Fills the database with FAKE but realistic, linked data, so every module has a
story to click into:
  - a live major incident (Xero down) caused by a recent change, with child incidents
  - problems with root causes, workarounds and known-error articles
  - changes in every state, with CAB approvals and a change freeze conflict
  - catalog requests waiting for approval, being fulfilled and completed
  - a CMDB where you can see what breaks if a server goes down

All times are relative to "now", so the demo always looks current.
Free hosting can wipe the database on restart, so app.py reloads this when empty.
"""

import random
from datetime import timedelta

import database as db
import helpdesk_rules as rules
import itsm

STAFF = [
    ("Olivia Brown", "Finance", "Accountant"), ("James Taylor", "Finance", "Finance Manager"),
    ("Ben Clarke", "Finance", "Payroll Officer"), ("Aisha Khan", "Sales", "Account Executive"),
    ("Noah Williams", "Sales", "Sales Manager"), ("Chloe Martin", "Sales", "Account Executive"),
    ("Arjun Mehta", "Sales", "Business Development Rep"), ("Sofia Garcia", "Marketing", "Marketing Manager"),
    ("Ethan Lee", "Marketing", "Marketing Coordinator"), ("Grace Kelly", "Marketing", "Content Specialist"),
    ("Isla Walker", "Marketing", "Graphic Designer"), ("Lucas Rossi", "Operations", "Operations Manager"),
    ("Mia Thompson", "Operations", "Logistics Officer"), ("Daniel Park", "Operations", "Warehouse Supervisor"),
    ("Sarah Jones", "Operations", "Fleet Coordinator"), ("Hannah White", "HR", "HR Advisor"),
    ("Ryan Murphy", "HR", "People & Culture Manager"), ("Zara Ahmed", "IT", "IT Infrastructure Manager"),
    ("Kenji Sato", "IT", "Network Engineer"),
]

# ---------------------------------------------------------------------------
# CMDB: (name, class, support group, criticality, description, extra fields)
# ---------------------------------------------------------------------------
CIS = [
    ("Payroll & finance", "Business service", "Applications", "High", "Pays staff and suppliers, runs month-end.", {}),
    ("Email & collaboration", "Business service", "Applications", "High", "Email, Teams and SharePoint for all staff.", {}),
    ("Sales CRM service", "Business service", "Applications", "High", "Customer records, quotes and pipeline.", {}),
    ("Warehouse operations", "Business service", "Infrastructure", "High", "Picking, packing and dispatch at the Welshpool warehouse.", {"location": "Welshpool"}),
    ("Remote access", "Business service", "Network", "Medium", "Lets staff work from home securely.", {}),
    ("Company website", "Business service", "Infrastructure", "Medium", "Public website contoso.com.au.", {}),
    ("Printing", "Business service", "Desktop Support", "Low", "Office printing on all floors.", {}),
    ("Office network & Wi-Fi", "Business service", "Network", "High", "Wired and wireless network at Perth CBD office.", {}),
    ("Xero", "Application", "Applications", "High", "Cloud accounting and payroll.", {}),
    ("Exchange Online", "Application", "Applications", "High", "Microsoft 365 email.", {}),
    ("Microsoft Teams", "Application", "Applications", "High", "Chat, calls and meetings.", {}),
    ("SharePoint Online", "Application", "Applications", "Medium", "Team sites and documents.", {}),
    ("Salesforce CRM", "Application", "Applications", "High", "CRM used by the sales team.", {}),
    ("Warehouse Management System", "Application", "Infrastructure", "High", "WMS used for stock and dispatch.", {}),
    ("Entra ID (Azure AD)", "Cloud service", "Security", "High", "Single sign-on and MFA for every cloud app.", {}),
    ("WMS app server APP01", "Server", "Infrastructure", "High", "Runs the WMS application.", {"ip_address": "10.10.2.21", "os": "Windows Server 2022", "location": "Welshpool"}),
    ("WMS database SQL01", "Database", "Infrastructure", "High", "SQL Server database for the WMS.", {"ip_address": "10.10.2.22", "os": "Windows Server 2022", "location": "Welshpool"}),
    ("File server FS01", "Server", "Infrastructure", "Medium", "Department shared drives.", {"ip_address": "10.10.1.10", "os": "Windows Server 2019", "location": "Perth CBD"}),
    ("Print server PS01", "Server", "Desktop Support", "Low", "Print queues for all floors.", {"ip_address": "10.10.1.15", "os": "Windows Server 2019", "location": "Perth CBD"}),
    ("Web server WEB01", "Server", "Infrastructure", "Medium", "Hosts the company website.", {"ip_address": "203.0.113.40", "os": "Ubuntu 22.04", "location": "Azure Australia East"}),
    ("Firewall FW01", "Network device", "Network", "High", "Internet firewall, Perth CBD.", {"ip_address": "10.10.0.1", "location": "Perth CBD"}),
    ("VPN gateway VPN01", "Network device", "Network", "Medium", "Remote access VPN appliance.", {"ip_address": "10.10.0.5", "os": "FortiOS 7.2", "location": "Perth CBD"}),
    ("Core switch SW01", "Network device", "Network", "High", "Core switch, comms room Level 1.", {"ip_address": "10.10.0.2", "location": "Perth CBD"}),
    ("Wi-Fi controller WLC01", "Network device", "Network", "Medium", "Manages all access points.", {"ip_address": "10.10.0.8", "location": "Perth CBD"}),
    ("Access point AP-L3-01", "Network device", "Network", "Low", "Level 3 open-plan area.", {"ip_address": "10.10.3.31", "location": "Perth CBD, Level 3"}),
    ("Warehouse access point AP-WH-01", "Network device", "Network", "High", "Wi-Fi for handheld scanners.", {"ip_address": "10.10.2.50", "location": "Welshpool"}),
]

RELATIONSHIPS = [  # (parent, relationship, child): parent needs child to work
    ("Payroll & finance", "Depends on", "Xero"), ("Xero", "Depends on", "Entra ID (Azure AD)"),
    ("Email & collaboration", "Depends on", "Exchange Online"), ("Email & collaboration", "Depends on", "Microsoft Teams"),
    ("Email & collaboration", "Depends on", "SharePoint Online"), ("Exchange Online", "Depends on", "Entra ID (Azure AD)"),
    ("Microsoft Teams", "Depends on", "Entra ID (Azure AD)"), ("SharePoint Online", "Depends on", "Entra ID (Azure AD)"),
    ("Sales CRM service", "Depends on", "Salesforce CRM"), ("Salesforce CRM", "Depends on", "Entra ID (Azure AD)"),
    ("Warehouse operations", "Depends on", "Warehouse Management System"),
    ("Warehouse operations", "Depends on", "Warehouse access point AP-WH-01"),
    ("Warehouse Management System", "Runs on", "WMS app server APP01"),
    ("Warehouse Management System", "Depends on", "WMS database SQL01"),
    ("WMS app server APP01", "Connects to", "Core switch SW01"),
    ("Warehouse access point AP-WH-01", "Depends on", "Wi-Fi controller WLC01"),
    ("Remote access", "Depends on", "VPN gateway VPN01"), ("VPN gateway VPN01", "Depends on", "Firewall FW01"),
    ("VPN gateway VPN01", "Depends on", "Entra ID (Azure AD)"),
    ("Company website", "Hosted on", "Web server WEB01"),
    ("Printing", "Depends on", "Print server PS01"), ("Print server PS01", "Connects to", "Core switch SW01"),
    ("Office network & Wi-Fi", "Depends on", "Firewall FW01"), ("Office network & Wi-Fi", "Depends on", "Core switch SW01"),
    ("Office network & Wi-Fi", "Depends on", "Wi-Fi controller WLC01"),
    ("Access point AP-L3-01", "Depends on", "Wi-Fi controller WLC01"),
    ("Wi-Fi controller WLC01", "Connects to", "Core switch SW01"), ("File server FS01", "Connects to", "Core switch SW01"),
    ("Firewall FW01", "Connects to", "Core switch SW01"),
]

# (title, category, description, impact, urgency, CI)
TICKET_TEMPLATES = [
    ("Cannot log in after password change", "Account & access",
     "Laptop says 'incorrect password' since I changed it this morning.", "Low", "High", "Entra ID (Azure AD)"),
    ("Outlook not receiving new emails", "Email", "Inbox has not updated since 9am. Sent items still work.",
     "Low", "Medium", "Exchange Online"),
    ("Printer on Level 2 jammed", "Printer", "Paper jam error on the Level 2 printer. Team can't print invoices.",
     "Medium", "Medium", "Print server PS01"),
    ("VPN keeps disconnecting", "Network", "VPN drops every 5-10 minutes when working from home.",
     "Low", "Medium", "VPN gateway VPN01"),
    ("Laptop screen flickering", "Hardware", "Screen flickers when the lid is moved. Started yesterday.",
     "Low", "Medium", None),
    ("Laptop won't charge", "Hardware", "Charging light doesn't come on with the usual charger.", "Low", "High", None),
    ("Suspicious email with link", "Security",
     "Got an email asking me to 'verify my Microsoft account'. Did not click.", "Medium", "High", "Exchange Online"),
    ("Teams calls dropping in boardroom", "Network", "Calls drop after a few minutes in the boardroom.",
     "Medium", "Medium", "Microsoft Teams"),
    ("OneDrive not syncing", "Software", "OneDrive shows a red cross and files aren't uploading.", "Low", "Medium",
     "SharePoint Online"),
    ("Not receiving MFA codes on phone", "Account & access",
     "Authenticator app stopped prompting. Can't sign in to email.", "Low", "High", "Entra ID (Azure AD)"),
    ("Wi-Fi slow on Level 3", "Network", "Video calls freeze and websites load slowly on Level 3.",
     "Medium", "Medium", "Access point AP-L3-01"),
    ("Excel crashes opening large file", "Software", "Excel closes when opening the monthly sales report.",
     "Low", "Medium", None),
    ("Keyboard keys not working", "Hardware", "Some keys on my laptop keyboard don't respond.", "Low", "Medium", None),
    ("Shared mailbox missing in Outlook", "Email", "The sales@ shared mailbox disappeared from Outlook.",
     "Medium", "Medium", "Exchange Online"),
    ("CRM very slow for whole sales team", "Software", "Every page in the CRM takes 20+ seconds to load.",
     "High", "Medium", "Salesforce CRM"),
    ("Teams camera not detected", "Software", "Teams says no camera found, but it works in the Camera app.",
     "Low", "Medium", "Microsoft Teams"),
]

WORK_NOTES = ["Called the user and reproduced the issue.", "Remote session completed, checking logs now.",
              "Asked the user to restart and test again.", "Checked the vendor's status page, no known outage.",
              "Checked recent changes on the CI: none in the last 7 days."]
HOLD_NOTES = [("Awaiting caller", "Waiting on the user to confirm a time for a remote session."),
              ("Awaiting vendor", "Waiting on a replacement part from the supplier."),
              ("Awaiting caller", "Left a voicemail, waiting for the user to call back.")]
COMMENTS = ["Hi, we're looking into this now and will update you shortly.",
            "Could you send a screenshot of the error, please?",
            "Thanks for your patience, a fix is on the way."]
RESOLUTIONS = [("Solved (permanently)", "Fixed and confirmed with the user."),
               ("Solved (permanently)", "Cleared cached credentials and re-synced the account. User confirmed it works."),
               ("Solved (permanently)", "Replaced the faulty part. Tested OK."),
               ("Solved (workaround)", "Applied the workaround from the known error article. Problem record tracks the fix."),
               ("Resolved by caller", "User confirmed it started working again after a restart.")]

KB = [  # (title, category, state, author, CI, views, yes, no, body)
    ("How to reset your password", "How-to", "Published", "Ankit Sakuja", "Entra ID (Azure AD)", 412, 88, 6,
     "1. Go to **passwordreset.microsoftonline.com**.\n2. Enter your work email and the characters shown.\n"
     "3. Verify with your Authenticator app or phone.\n4. Choose a new password (at least 14 characters).\n\n"
     "Your laptop may ask for the **old** password once until it connects to the office network or VPN."),
    ("Set up Microsoft Authenticator (MFA)", "How-to", "Published", "Priya Sharma", "Entra ID (Azure AD)", 305, 61, 4,
     "1. Install **Microsoft Authenticator** from the App Store or Google Play.\n2. On your computer go to "
     "**aka.ms/mysecurityinfo** and choose *Add sign-in method → Authenticator app*.\n3. Scan the QR code with the app.\n"
     "4. Approve the test notification.\n\nNew phone? Ask the Service Desk to reset MFA first."),
    ("Connect to the VPN from home", "How-to", "Published", "Kenji Sato", "VPN gateway VPN01", 268, 49, 7,
     "1. Open **FortiClient** from the Start menu.\n2. Choose the *Contoso VPN* profile and sign in with your work email.\n"
     "3. Approve the MFA prompt.\n\nYou need VPN access first: order **VPN access** in the Service Portal."),
    ("Outlook not updating: how to fix", "Troubleshooting", "Published", "Mei Chen", "Exchange Online", 221, 40, 9,
     "1. Check the bottom bar of Outlook. If it says **Working offline**, click *Send/Receive → Work Offline* to turn it off.\n"
     "2. Close Outlook, wait 10 seconds and open it again.\n3. Still stuck? Sign out of Office (File → Account → Sign out) and back in."),
    ("Add a shared mailbox in Outlook", "How-to", "Published", "Ankit Sakuja", "Exchange Online", 140, 30, 2,
     "Shared mailboxes appear automatically within an hour of access being granted.\n\nTo add one manually: "
     "**File → Account settings → Change → More settings → Advanced → Add**, then type the mailbox name."),
    ("Printer shows a paper jam", "Troubleshooting", "Published", "Jack Wilson", "Print server PS01", 97, 15, 5,
     "1. Open tray 2 and the side door.\n2. Pull paper out **in the direction it travels**.\n3. Close all doors.\n\n"
     "If the error stays, log an incident: the rollers may need replacing."),
    ("How to report a phishing email", "Policy", "Published", "Tom O'Brien", "Exchange Online", 188, 52, 1,
     "**Don't click links or open attachments.**\n\n1. In Outlook, select the email and click **Report → Phishing**.\n"
     "2. Delete it.\n3. If you clicked a link or entered your password, call the Service Desk straight away on ext. 4000."),
    ("Laptop screen flickers", "Troubleshooting", "Published", "Priya Sharma", None, 64, 9, 4,
     "1. Update the display driver from **Company Portal → Updates**.\n2. Turn off *Adaptive brightness*.\n"
     "3. If it flickers when you move the lid, the hinge cable is worn: log an incident for a repair."),
    ("Teams calls dropping", "Troubleshooting", "Published", "Kenji Sato", "Microsoft Teams", 120, 18, 8,
     "1. Use the **wired** network in meeting rooms where you can.\n2. Close other apps using the camera.\n"
     "3. Check Teams is up to date: *Settings → About Teams*."),
    ("Acceptable use of IT policy", "Policy", "Published", "Zara Ahmed", None, 75, 6, 0,
     "Company devices and accounts are for business use. Don't share passwords, install unapproved software "
     "or store company data on personal drives. Breaches are reported to HR."),
    ("Password policy", "Policy", "Published", "Zara Ahmed", "Entra ID (Azure AD)", 90, 12, 2,
     "Passwords must be at least **14 characters**, can't reuse your last 5, and are checked against known "
     "breached passwords. MFA is required for every account."),
    ("How to order new hardware or software", "How-to", "Published", "Ankit Sakuja", None, 150, 33, 1,
     "Use **Service Portal → Request something**. Most items need your manager's approval, which is sent "
     "automatically. You can track progress under **My requests**."),
    ("OneDrive sync stuck: fixes", "Troubleshooting", "Draft", "Priya Sharma", "SharePoint Online", 0, 0, 0,
     "1. Click the OneDrive cloud icon → *Pause syncing* → *Resume syncing*.\n2. Check you have free disk space.\n"
     "3. Reset OneDrive: run `%localappdata%\\Microsoft\\OneDrive\\onedrive.exe /reset`."),
    ("Wi-Fi tips for Level 3", "Troubleshooting", "Review", "Kenji Sato", "Access point AP-L3-01", 0, 0, 0,
     "While the new access point is being installed, join **Contoso-5G** (not Contoso) and sit near the kitchen "
     "for video calls."),
]


def load_sample_data():
    """Wipe everything and load a fresh set of linked demo data."""
    db.drop_tables()
    db.create_tables()
    rng = random.Random(47)
    now = rules.now()
    ago = lambda **kw: now - timedelta(**kw)  # noqa: E731

    # --- Configuration: SLAs, groups, catalog ---------------------------------
    for p, (resp, res) in rules.DEFAULT_SLAS.items():
        db.run_action("INSERT INTO sla_definitions VALUES (?, ?, ?)", (p, resp, res))
    rules.set_sla_hours(db.get_sla_definitions())
    for name, (manager, members) in rules.GROUPS.items():
        db.add_group(name, manager, f"{name} team", members)
    itsm.load_catalog()

    # --- Staff ----------------------------------------------------------------
    for name, dept, title in STAFF:
        db.add_staff(name, dept, title, at=ago(days=rng.randint(200, 900)),
                     location="Welshpool" if title.startswith("Warehouse") or title.startswith("Logistics") else "Perth CBD")
    names = [s[0] for s in STAFF if s[1] != "IT"]

    # --- CMDB -------------------------------------------------------------------
    ci = {}
    for name, cls, group, crit, desc, extra in CIS:
        owner = {"Payroll & finance": "James Taylor", "Sales CRM service": "Noah Williams",
                 "Warehouse operations": "Lucas Rossi"}.get(name, rules.GROUPS[group][0])
        ci[name] = itsm.add_ci(name, cls, group, actor="Zara Ahmed", criticality=crit, description=desc,
                               owner=owner, **extra)
    for parent, rel, child in RELATIONSHIPS:
        itsm.add_relationship(ci[parent], ci[child], rel, actor="Zara Ahmed")
    db.run_action("UPDATE cis SET status = 'Non-operational' WHERE id = ?", (ci["Xero"],))
    db.run_action("UPDATE cis SET status = 'Degraded' WHERE id IN (?, ?)", (ci["Access point AP-L3-01"],
                                                                          ci["Warehouse access point AP-WH-01"]))

    # --- Knowledge --------------------------------------------------------------
    kb = {}
    for title, cat, state, author, ci_name, views, yes, no, body in KB:
        kb[title] = itsm.add_article(title, cat, body, author, state=state, ci_id=ci.get(ci_name),
                                     at=ago(days=rng.randint(10, 300)), views=views, yes=yes, no=no)

    # --- Assets (before requests, so request-created assets get the next tags) ---
    load_assets(rng, now, names)

    # --- Incidents: a realistic random mix -------------------------------------
    for _ in range(48):
        title, category, description, impact, urgency, ci_name = rng.choice(TICKET_TEMPLATES)
        if rng.random() < 0.3:
            impact = rng.choice(rules.IMPACT_LEVELS[1:])
        priority = rules.get_priority(impact, urgency)
        status = rng.choices(["New", "In Progress", "On Hold", "Resolved"], weights=[2, 3, 2, 8])[0]
        target = rules.SLA_HOURS[priority]
        if status == "Resolved":
            created_at = ago(hours=rng.uniform(6, 24 * 12))
            end = min(created_at + timedelta(hours=target * rng.uniform(0.2, 1.35)), ago(minutes=10))
        else:
            created_at = ago(hours=rng.uniform(0.3, target * 1.6))
            end = now
        created_at = created_at.replace(microsecond=0)
        channel = rng.choices(rules.CHANNELS[:4], weights=[5, 3, 3, 1])[0]
        tid = db.add_ticket(title, description, rng.choice(names), category, impact, urgency,
                            created_at=created_at, channel=channel, ci_id=ci.get(ci_name))
        if status == "New" and rng.random() < 0.6:
            continue
        group = rules.CATEGORY_GROUP[category]
        tech = rng.choice(rules.GROUPS[group][1])
        step = (end - created_at) / 4
        t = created_at + step * 0.5
        db.update_ticket(tid, tech, at=t, assigned_to=tech)
        if status == "New":
            continue
        db.update_ticket(tid, tech, at=t + step * 0.2, status="In Progress")
        db.add_ticket_note(tid, tech, rng.choice(WORK_NOTES), at=t + step * 0.6)
        if rng.random() < 0.4:
            db.add_ticket_note(tid, tech, rng.choice(COMMENTS), kind="comment", at=t + step * 0.8)
        if status in ("On Hold", "Resolved") and rng.random() < 0.6:
            reason, note = rng.choice(HOLD_NOTES)
            db.update_ticket(tid, tech, at=t + step * 1.5, status="On Hold", hold_reason=reason)
            db.add_ticket_note(tid, tech, note, at=t + step * 1.5)
            if status == "Resolved":
                db.update_ticket(tid, tech, at=t + step * 2.5, status="In Progress")
        if status == "Resolved":
            code, note = rng.choice(RESOLUTIONS)
            db.add_ticket_note(tid, tech, note, kind="resolution", at=end)
            db.update_ticket(tid, tech, at=end, status="Resolved", close_code=code)
            if rng.random() < 0.55:
                db.set_csat(tid, rng.choices([5, 4, 3, 2], weights=[6, 4, 1, 1])[0],
                            db.get_ticket(tid)["requester"])

    tickets = db.get_tickets()
    def by_ci(name, before):
        """Incidents on a CI that were logged before the problem was raised."""
        return tickets[(tickets["ci_id"] == ci[name]) & (tickets["created_at"] < before)]["id"].tolist()

    # --- Problems ---------------------------------------------------------------
    for i, who in enumerate(["Sarah Jones", "Arjun Mehta", "Grace Kelly", "Chloe Martin"]):
        start = ago(days=8 - i, hours=5)
        vid = db.add_ticket("VPN keeps disconnecting", "VPN drops every few minutes when working from home.", who,
                            "Network", "Low", "Medium", created_at=start, channel=rng.choice(rules.CHANNELS[:3]),
                            ci_id=ci["VPN gateway VPN01"])
        db.update_ticket(vid, "Tom O'Brien", at=start + timedelta(hours=1), assigned_to="Tom O'Brien", status="In Progress")
        if i < 3:
            db.add_ticket_note(vid, "Tom O'Brien", "Reinstalled FortiClient; stable for now.", kind="resolution",
                               at=start + timedelta(hours=5))
            db.update_ticket(vid, "Tom O'Brien", at=start + timedelta(hours=5), status="Resolved",
                             close_code="Solved (workaround)")
    tickets = db.get_tickets()
    vpn = itsm.add_problem("VPN drops every 5-10 minutes for home users",
                           "Many incidents report the VPN disconnecting. Pattern: home users on NBN, since firmware 7.0.",
                           "P2", "Network", "Kenji Sato", ci_id=ci["VPN gateway VPN01"], at=ago(days=4),
                           incident_ids=by_ci("VPN gateway VPN01", ago(days=4)))
    itsm.update_problem(vpn, "Kenji Sato", at=ago(days=3, hours=20), assigned_to="Kenji Sato", state="Assess")
    itsm.update_problem(vpn, "Kenji Sato", at=ago(days=3), state="Root Cause Analysis",
                        root_cause="Known bug in FortiOS 7.0: idle timeout ignores keep-alive packets on some NBN routers.",
                        workaround="In FortiClient set 'Keep alive' to 30 seconds (Settings → VPN → Advanced).")
    itsm.publish_known_error_article(vpn, "Kenji Sato")
    itsm.update_problem(vpn, "Kenji Sato", at=ago(days=2, hours=12), state="Fix in Progress",
                        fix_notes="Upgrade VPN01 to FortiOS 7.2.8 (vendor fix). Change raised.")

    outlook = itsm.add_problem("Outlook stops syncing after a password change",
                               "Users must restart Outlook twice after changing their password.",
                               "P3", "Applications", "Mei Chen", ci_id=ci["Exchange Online"], at=ago(days=5),
                               incident_ids=by_ci("Exchange Online", ago(days=5))[:4])
    itsm.update_problem(outlook, "Mei Chen", at=ago(days=4, hours=12), assigned_to="Mei Chen", state="Root Cause Analysis",
                        root_cause="Cached credentials in Windows Credential Manager are not refreshed by the old Outlook build.",
                        workaround="Remove the 'MicrosoftOffice16' entries in Credential Manager, then reopen Outlook.",
                        known_error=1)
    itsm.update_problem(outlook, "Mei Chen", at=ago(days=4), state="Fix in Progress",
                        fix_notes="Roll out Microsoft 365 Apps current channel via Intune.")

    wifi = itsm.add_problem("Level 3 Wi-Fi slow during the afternoon",
                            "Repeat incidents about slow Wi-Fi on Level 3 between 1pm and 5pm.",
                            "P3", "Network", "Tom O'Brien", ci_id=ci["Access point AP-L3-01"], at=ago(days=2),
                            incident_ids=by_ci("Access point AP-L3-01", ago(days=2)))
    itsm.update_problem(wifi, "Tom O'Brien", at=ago(days=1, hours=18), assigned_to="Tom O'Brien", state="Assess")

    for i, who in enumerate(["Olivia Brown", "Ben Clarke", "James Taylor"]):
        start = ago(days=36 - i * 2, hours=3)
        old_id = db.add_ticket("Printer on Level 2 jammed", "Paper jam error again on the Level 2 printer.", who, "Printer",
                               "Medium", "Medium", created_at=start, channel="Phone", ci_id=ci["Print server PS01"])
        db.update_ticket(old_id, "Jack Wilson", at=start + timedelta(minutes=30), assigned_to="Jack Wilson",
                         status="In Progress")
        db.add_ticket_note(old_id, "Jack Wilson", "Cleared the jam from tray 2.", kind="resolution", at=start + timedelta(hours=2))
        db.update_ticket(old_id, "Jack Wilson", at=start + timedelta(hours=2), status="Resolved",
                         close_code="Solved (workaround)")
    tickets = db.get_tickets()
    printer = itsm.add_problem("Level 2 printer jams several times a week",
                               "Same printer, same jam error, five incidents in a month.", "P4", "Desktop Support",
                               "Jack Wilson", ci_id=ci["Print server PS01"], at=ago(days=30),
                               incident_ids=by_ci("Print server PS01", ago(days=30))[:3])
    itsm.update_problem(printer, "Jack Wilson", at=ago(days=28), assigned_to="Jack Wilson", state="Root Cause Analysis",
                        root_cause="Worn pick-up rollers on tray 2.")

    itsm.add_problem("Excel crashes opening large reports", "Several users, files over 50 MB.", "P4",
                             "Applications", "Ankit Sakuja", at=ago(hours=10),
                             incident_ids=tickets[tickets["title"].str.startswith("Excel") &
                                                  (tickets["created_at"] < ago(hours=10))]["id"].tolist()[:3])

    # --- Changes ----------------------------------------------------------------
    def change(title, ctype, group, ci_name, start, hours, score, requested_by, actor, desc="", plan="", backout="",
               test="", problem=None, created=None, path=(), approve=True, close=None, assignee=None):
        cid = itsm.add_change(title, desc or title, ctype, group, requested_by, start, start + timedelta(hours=hours),
                              actor, ci_id=ci.get(ci_name), risk_score=score, implementation_plan=plan,
                              backout_plan=backout, test_plan=test, problem_id=problem,
                              justification=desc or title,
                              at=min(created or start - timedelta(days=5), now - timedelta(hours=1)),
                              impact="High" if score >= 6 else "Medium" if score >= 3 else "Low")
        itsm.update_change(cid, actor, assigned_to=assignee or actor)
        created_at = min(created or start - timedelta(days=5), now - timedelta(hours=1))
        gap = (start - created_at) / (len(path) + 3) if start > created_at else timedelta(minutes=5)
        gap = min(gap, timedelta(hours=6))
        t = created_at + gap
        for target in path:
            state = itsm.get_change(cid).state
            if state == target:
                continue
            if state == "Authorize":  # the CAB approves, which moves it to Scheduled
                approvals = itsm.get_approvals("change", cid)
                for i, a in enumerate(approvals.itertuples()):
                    itsm.decide(int(a.id), "Approved", a.approver, "Looks fine, back-out plan is clear.",
                                at=min(t + gap * (i + 1) / (len(approvals) + 1), now))
                t += gap
                continue
            when = {"Implement": start, "Review": start + timedelta(hours=hours),
                    "Closed": start + timedelta(hours=hours + 2)}.get(target, t)
            itsm.move_change(cid, actor, at=min(when, now),
                             close_code=close[0] if target == "Closed" and close else None,
                             close_notes=close[1] if target == "Closed" and close else None)
            t += gap
        if itsm.get_change(cid).state == "Authorize" and approve in ("partial", "reject"):
            a = itsm.get_approvals("change", cid).iloc[-1]
            if approve == "partial":
                itsm.decide(int(a.id), "Approved", a.approver, "Approved, as long as it's after hours.", at=min(t, now))
            else:
                itsm.decide(int(a.id), "Rejected", a.approver,
                            "Clashes with the payroll run. Re-plan after month end.", at=min(t, now))
        return cid

    full = ["Assess", "Authorize", "Scheduled", "Implement", "Review", "Closed"]
    sso = change("Update Entra ID conditional access policy for finance apps", "Normal", "Security",
                 "Entra ID (Azure AD)", (now - timedelta(days=1)).replace(hour=19), 1, 5, "Tom O'Brien", "Tom O'Brien",
                 desc="Require compliant devices for Xero and other finance apps.",
                 plan="Edit the CA policy 'Finance apps' in Entra admin centre and enable it.",
                 backout="Set the policy back to Report-only.", test="Sign in to Xero from a compliant device.",
                 created=ago(days=6), path=["Assess", "Authorize", "Scheduled", "Implement", "Review"])
    change("EMERGENCY: roll back conditional access policy blocking Xero sign-in", "Emergency", "Security",
                     "Entra ID (Azure AD)", ago(minutes=40), 1, 4, "Mei Chen", "Tom O'Brien",
                     desc="Finance cannot sign in to Xero since the CA policy change. Payroll runs today.",
                     plan="Set the 'Finance apps' CA policy to Report-only.", backout="Re-enable the policy.",
                     test="Finance users sign in to Xero.", created=ago(minutes=55),
                     path=["Authorize", "Scheduled", "Implement"])
    change("Upgrade VPN01 firmware to FortiOS 7.2.8", "Normal", "Network", "VPN gateway VPN01",
                     ago(days=-3, hours=-19), 2, 5, "Kenji Sato", "Kenji Sato", problem=vpn,
                     desc="Vendor fix for the VPN disconnect problem.", plan="Back up config, upload firmware, reboot.",
                     backout="Boot from the previous firmware partition.", test="Connect from home for 30 minutes.",
                     created=ago(days=2), path=["Assess", "Authorize"], approve="partial")
    change("Replace tray 2 rollers on Level 2 printer", "Normal", "Desktop Support", "Print server PS01",
                         ago(days=20), 1, 1, "Jack Wilson", "Jack Wilson", problem=printer, created=ago(days=26),
                         path=full, close=("Successful", "Rollers replaced, 200 test pages without a jam."))
    itsm.update_problem(printer, "Jack Wilson", at=ago(days=19), state="Resolved", fix_notes="Rollers replaced under change.")
    itsm.update_problem(printer, "Jack Wilson", at=ago(days=12), state="Closed")
    for i, std in enumerate(rules.STANDARD_CHANGES):
        start = ago(days=rng.randint(3, 18), hours=-rng.randint(18, 22)) if i < 3 else ago(days=-2, hours=-20)
        path = ["Scheduled", "Implement", "Review", "Closed"] if i < 3 else ["Scheduled"]
        change(std["name"], "Standard", std["group"], std["ci"], start, std["hours"], 0, std["group"] == "Network"
               and "Kenji Sato" or "Zara Ahmed", rules.GROUPS[std["group"]][0], plan=std["plan"], backout=std["backout"],
               test=std["test"], created=start - timedelta(days=2), path=path, close=("Successful", "Done as per template."))
    change("Upgrade WMS to version 9.4", "Normal", "Infrastructure", "Warehouse Management System",
           ago(days=-6, hours=-18), 4, 7, "Lucas Rossi", "Zara Ahmed",
           desc="New version adds batch picking for the warehouse.",
           plan="Stop WMS services, back up SQL01, run the installer, start services.",
           backout="Restore the SQL01 backup and reinstall 9.3.", test="Warehouse team picks 10 test orders.",
           created=ago(days=1), path=["Assess"])
    change("Replace Level 3 access point", "Normal", "Network", "Access point AP-L3-01", ago(days=-9, hours=-19), 2, 2,
           "Tom O'Brien", "Tom O'Brien", desc="New Wi-Fi 6 access point for Level 3.", created=ago(hours=6), path=[])
    change("Migrate file shares to SharePoint (pilot: Marketing)", "Normal", "Infrastructure", "File server FS01",
           ago(days=11), 6, 4, "Sofia Garcia", "Zara Ahmed", created=ago(days=18), path=full,
           close=("Successful with issues", "Two users lost mapped drives for an hour; fixed with a login script."))
    change("Firewall rule clean-up", "Normal", "Network", "Firewall FW01", ago(days=8), 2, 6, "Kenji Sato", "Kenji Sato",
           created=ago(days=12), path=full, close=("Unsuccessful", "Removed a rule still in use by the website. Rolled back."))
    change("Xero bank feed connector upgrade", "Normal", "Applications", "Xero", ago(days=-14), 2, 4, "James Taylor",
           "Mei Chen", created=ago(days=3), path=["Assess", "Authorize"], approve="reject")

    # --- Major incident: Xero down, caused by the conditional access change -----
    p1_start = ago(hours=3, minutes=15)
    p1 = db.add_ticket("Xero down for the whole finance team",
                       "Nobody in Finance can sign in to Xero ('Access blocked by your organisation'). Payroll has to run today.",
                       "James Taylor", "Software", "High", "High", created_at=p1_start, channel="Phone",
                       ci_id=ci["Xero"])
    db.update_ticket(p1, "Ankit Sakuja", at=p1_start + timedelta(minutes=3), assigned_to="Mei Chen")
    db.update_ticket(p1, "Mei Chen", at=p1_start + timedelta(minutes=5), status="In Progress")
    db.accept_major(p1, "Mei Chen", "All Finance staff blocked from Xero. Payroll for 140 staff must run by 5pm today.",
                    "Teams bridge: 'MI – Xero sign-in' · dial-in 08 6555 0100, code 4471", at=p1_start + timedelta(minutes=12))
    for i, child_from in enumerate(["Olivia Brown", "Ben Clarke"]):
        cid_ = db.add_ticket("Can't log in to Xero", "Says access blocked by your organisation.", child_from, "Software",
                             "Low", "High", created_at=p1_start + timedelta(minutes=8 + i * 6), channel="Self-service portal",
                             ci_id=ci["Xero"])
        db.update_ticket(cid_, "Mei Chen", at=p1_start + timedelta(minutes=20), parent_id=p1, status="On Hold",
                         hold_reason="Awaiting problem")
        db.add_ticket_note(cid_, "Mei Chen", "Linked to major incident. Updates will be posted on the parent.",
                           kind="comment", at=p1_start + timedelta(minutes=21))
    db.add_ticket_note(p1, "Mei Chen", "Confirmed all Finance users affected. Sign-in logs show 'blocked by conditional access'.",
                       at=p1_start + timedelta(minutes=25))
    db.send_major_update(p1, "Mei Chen", "Investigating: Finance can't sign in to Xero. Next update in 1 hour.",
                         at=p1_start + timedelta(minutes=30))
    db.update_ticket(p1, "Mei Chen", at=p1_start + timedelta(hours=1), change_id=sso)
    db.add_ticket_note(p1, "Mei Chen", "Cause found: last night's conditional access change (see change link). "
                       "Emergency change raised to roll it back.", at=p1_start + timedelta(hours=2, minutes=20))
    db.send_major_update(p1, "Mei Chen", "Cause identified (recent security policy change). Emergency rollback approved, "
                         "being applied now. Next update in 1 hour.", at=p1_start + timedelta(hours=2, minutes=30))
    for i, task in enumerate(db.get_major_tasks(p1)["id"][:5]):
        db.set_major_task(int(task), True, "Mei Chen", at=p1_start + timedelta(minutes=15 + i * 25))

    # A past major incident, resolved with a completed post-incident review
    old = ago(days=9, hours=4)
    mi2 = db.add_ticket("Internet down at Perth CBD office", "No internet on any floor. Phones and Teams down.",
                        "Lucas Rossi", "Network", "High", "High", created_at=old, channel="Monitoring alert",
                        ci_id=ci["Firewall FW01"])
    db.update_ticket(mi2, "Kenji Sato", at=old + timedelta(minutes=2), assigned_to="Kenji Sato", status="In Progress")
    db.accept_major(mi2, "Mei Chen", "Whole office offline (85 staff). Warehouse unaffected.", "Teams bridge (mobile hotspot)",
                    at=old + timedelta(minutes=9))
    db.send_major_update(mi2, "Mei Chen", "ISP confirms a fibre cut nearby. Failing over to 4G backup.", at=old + timedelta(minutes=40))
    db.add_ticket_note(mi2, "Kenji Sato", "Failover to the 4G backup link worked. Fibre repaired by the ISP at 2:10pm.",
                       kind="resolution", at=old + timedelta(hours=2, minutes=50))
    db.update_ticket(mi2, "Kenji Sato", at=old + timedelta(hours=2, minutes=50), status="Resolved",
                     close_code="Solved (permanently)")
    for i, task in enumerate(db.get_major_tasks(mi2)["id"]):
        db.set_major_task(int(task), True, "Mei Chen", at=old + timedelta(minutes=12 + i * 20))
    db.save_pir(mi2, "Mei Chen", "Office internet was down for 2h 50m after a fibre cut by roadworks.",
                "Single internet link; the 4G backup had to be switched on by hand.",
                "1. Configure automatic failover on FW01 (CHG to be raised, owner Kenji).\n2. Order a second fibre "
                "from a different provider (owner Zara, by end of quarter).",
                "The bridge started in 9 minutes. Stakeholder updates went out on time. Failover took too long.",
                at=old + timedelta(days=2))

    # A P1 just proposed, waiting for the major incident manager
    wh = db.add_ticket("Warehouse scanners can't connect to WMS", "All handheld scanners show 'server not found'. "
                       "Dispatch has stopped.", "Daniel Park", "Network", "High", "High", created_at=ago(minutes=22),
                       channel="Phone", ci_id=ci["Warehouse access point AP-WH-01"])
    db.update_ticket(wh, "Ankit Sakuja", at=ago(minutes=18), assigned_to="Kenji Sato")

    # --- Catalog requests ---------------------------------------------------------
    catalog = itsm.get_catalog().set_index("name")["id"]
    orders = [  # (item, requested_for, answers, days ago, outcome)
        ("New laptop", "Sophie Nguyen", {"Model": "Lenovo ThinkPad T14", "Reason": "New starter", "Notes for IT": "Starts Monday"}, 3, "fulfil1"),
        ("New laptop", "Ethan Lee", {"Model": "MacBook Air M2", "Reason": "Replacement (old)", "Notes for IT": ""}, 0.2, "waiting"),
        ("Mobile phone", "Chloe Martin", {"Model": "iPhone 15", "Keep existing number?": True}, 0.5, "waiting"),
        ("Software licence", "Olivia Brown", {"Software": "Power BI Pro", "Business reason": "Month-end dashboards"}, 1, "waiting"),
        ("Shared drive or SharePoint access", "Mia Thompson", {"Folder or site": "Finance shared drive", "Access level": "Read only"}, 4, "rejected"),
        ("Software licence", "Grace Kelly", {"Software": "Adobe Acrobat Pro", "Business reason": "Edit PDF brochures"}, 6, "complete"),
        ("Monitor, keyboard or headset", "Arjun Mehta", {"Item": "27\" monitor", "Desk location": "L4 desk 12"}, 2, "fulfil0"),
        ("VPN access", "Sarah Jones", {"Needed from": str((now + timedelta(days=2)).date())}, 1.5, "fulfil0"),
        ("Email distribution list or Teams channel", "Noah Williams", {"Type": "Teams channel", "Name": "Q1 Key Accounts", "Members": "Sales team"}, 5, "complete"),
        ("New laptop", "Ben Clarke", {"Model": "Dell Latitude 5440", "Reason": "Replacement (faulty)", "Notes for IT": "Hinge broken"}, 9, "complete"),
        ("Guest Wi-Fi for a visitor", "Hannah White", {"Visitor name": "Auditor from KPMG", "Visit date": str(now.date())}, 0.1, "fulfil0"),
    ]
    for item, who, answers, days, outcome in orders:
        at = ago(days=days)
        opened_by = who if who != "Sophie Nguyen" else "Hannah White"
        _, ritm = itsm.submit_request(int(catalog[item]), who, opened_by, answers, at=at)
        pending = itsm.get_approvals("ritm", ritm, state="Requested")
        if outcome == "rejected":
            a = pending.iloc[0]
            itsm.decide(int(a.id), "Rejected", a.approver, "Operations doesn't need Finance data. Ask for a report instead.",
                        at=min(at + timedelta(hours=3), now))
            continue
        if outcome == "waiting":
            continue
        for a in pending.itertuples():
            itsm.decide(int(a.id), "Approved", a.approver, "Approved.", at=min(at + timedelta(hours=2), now))
        tasks_to_close = {"fulfil0": 0, "fulfil1": 1, "complete": 9}[outcome]
        t = at + timedelta(hours=4)
        for _ in range(tasks_to_close):
            open_tasks = itsm.get_catalog_tasks()
            open_tasks = open_tasks[(open_tasks["ritm_id"] == ritm) & open_tasks["state"].isin(rules.TASK_OPEN)]
            if open_tasks.empty:
                break
            task = open_tasks.iloc[0]
            tech = rules.GROUPS[task.assignment_group][1][0]
            itsm.update_task(int(task.id), tech, at=min(t, now), assigned_to=tech)
            itsm.update_task(int(task.id), tech, at=min(t + timedelta(hours=5), now), state="Closed Complete")
            t += timedelta(hours=20)
        if outcome == "fulfil1":
            open_tasks = itsm.get_catalog_tasks()
            task = open_tasks[(open_tasks["ritm_id"] == ritm) & open_tasks["state"].isin(rules.TASK_OPEN)].iloc[0]
            itsm.update_task(int(task.id), "Priya Sharma", at=min(t, now), assigned_to="Priya Sharma", state="Work in Progress")

    # --- Checklists ---------------------------------------------------------------
    first = db.create_checklist("Sophie Nguyen", "Onboarding", "Sales", now + timedelta(days=3),
                                actor="Hannah White", at=ago(days=4))
    db.add_staff("Liam Patel", "Finance", "Graduate Accountant", actor="Hannah White", at=ago(days=8))
    second = db.create_checklist("Liam Patel", "Onboarding", "Finance", now - timedelta(days=1),
                                 actor="Hannah White", at=ago(days=8))
    third = db.create_checklist("Aisha Khan", "Offboarding", "Sales", now + timedelta(days=5),
                                actor="Ryan Murphy", at=ago(days=2))
    for checklist_id, how_many in [(first, 2), (second, 7), (third, 2)]:
        tasks = db.get_tasks(checklist_id)
        for i, task_id in enumerate(tasks[tasks["asset_id"].isna()]["id"][:how_many]):
            db.set_task_done(int(task_id), True, actor=rng.choice(rules.AGENTS), at=ago(hours=30 - i * 3))

    # --- Scheduled job, saved reports, read notifications ------------------------
    db.run_auto_close()
    itsm.save_report("Open incidents by assignment group", "Incidents", "Assignment group", "Priority", "Bar", True,
                     "Ankit Sakuja")
    itsm.save_report("Changes by type and close code", "Changes", "Type", "Close code", "Bar", False, "Zara Ahmed")
    itsm.save_report("Requested items by stage", "Requested items", "Stage", None, "Table", False, "Ankit Sakuja")
    db.run_action("UPDATE notifications SET is_read = 1 WHERE at < ?", (db.to_text(ago(hours=6)),))


def load_assets(rng, now, names):
    def bought(min_years, max_years):
        return (now - timedelta(days=rng.randint(int(min_years * 365), int(max_years * 365)))).date()

    def serial():
        return "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") for _ in range(10))

    def add(asset_type, model, holder, status, purchased):
        db.add_asset(asset_type, model, holder, status, purchased, serial(), actor="Zara Ahmed",
                     at=now - timedelta(days=(now.date() - purchased).days))

    laptops = ["Dell Latitude 5440", "Lenovo ThinkPad T14", "HP EliteBook 840", "MacBook Air M2"]
    for name in names:
        add("Laptop", rng.choice(laptops), name, "In use", bought(0.3, 4.5))
    add("Laptop", "Dell Latitude 5440", None, "In stock", bought(0.1, 0.4))
    add("Laptop", "Lenovo ThinkPad T14", None, "In stock", bought(0.1, 0.4))
    add("Laptop", "HP EliteBook 840", None, "Repair", bought(2, 3))
    add("Laptop", "HP EliteBook 830", None, "Retired", bought(5, 6))
    for name in rng.sample(names, 10):
        add("Phone", rng.choice(["iPhone 15", "iPhone 14", "Samsung Galaxy S23"]), name, "In use", bought(0.2, 3))
    add("Phone", "iPhone 15", None, "In stock", bought(0.1, 0.3))
    add("Phone", "iPhone 12", None, "Repair", bought(3, 4))
    for name in rng.sample(names, 12):
        add("Licence", rng.choice(["Microsoft 365 Business Premium", "Adobe Acrobat Pro", "Xero Standard", "Zoom Pro"]),
            name, "In use", bought(0.1, 1))
    add("Licence", "Adobe Acrobat Pro", None, "In stock", bought(0.1, 1))
    add("Licence", "Microsoft 365 Business Premium", None, "In stock", bought(0.1, 1))
    db.add_staff("Sophie Nguyen", "Sales", "Account Executive", actor="Hannah White", at=now - timedelta(days=4))
