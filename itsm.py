"""
itsm.py
-------
Data functions for the other ITSM modules, modelled on how ServiceNow structures them:

  Problem management   PRB  - finds and fixes the root cause behind repeat incidents
  Change management    CHG  - plans, risk-assesses, approves (CAB) and schedules changes
  Approvals                 - one approval record per approver (like sysapproval_approver)
  Service catalog      REQ / RITM / SCTASK - employee orders, manager approval, fulfilment tasks
  Knowledge            KB   - articles with a Draft → Review → Published life cycle
  CMDB                      - configuration items and how they depend on each other
  Global search and the report builder's data

Each module's business rules (what happens automatically when something changes)
are in the functions below, with a comment saying what they do.
"""

import json
from datetime import timedelta

import pandas as pd

import database as db
import helpdesk_rules as rules
from database import clean, dates, log_activity, notify, run_action, run_query, to_text


# ===========================================================================
# CMDB
# ===========================================================================
def get_cis():
    return run_query("SELECT * FROM cis ORDER BY ci_class, name")


def get_ci(ci_id):
    df = run_query("SELECT * FROM cis WHERE id = ?", (int(ci_id),))
    return None if df.empty else clean(df.iloc[0])


def ci_id_by_name(name):
    df = run_query("SELECT id FROM cis WHERE name = ?", (name,))
    return None if df.empty else int(df["id"][0])


def add_ci(name, ci_class, support_group, actor="System", **fields):
    cols = ["name", "ci_class", "support_group"] + list(fields)
    ci_id = run_action(f"INSERT INTO cis ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       (name, ci_class, support_group, *fields.values()))
    log_activity("ci", ci_id, actor, "created", f"Added to the CMDB as a {ci_class}")
    return ci_id


def update_ci(ci_id, actor, **fields):
    current = get_ci(ci_id)
    new = {k: v for k, v in fields.items() if current[k] != v}
    if not new:
        return False
    run_action(f"UPDATE cis SET {', '.join(f'{k} = ?' for k in new)} WHERE id = ?", (*new.values(), ci_id))
    for k, v in new.items():
        log_activity("ci", ci_id, actor, "status", f"{k.replace('_', ' ').capitalize()}: {current[k]} → {v}")
    return True


def add_relationship(parent_id, child_id, rel_type, actor="System"):
    run_action("INSERT INTO ci_relationships (parent_id, child_id, rel_type) VALUES (?, ?, ?)",
               (parent_id, child_id, rel_type))
    log_activity("ci", parent_id, actor, "created", f"Relationship added: {rel_type} {db.ci_name(child_id)}")


def get_relationships():
    return run_query("""SELECT r.*, p.name AS parent, c.name AS child, p.ci_class AS parent_class,
                        c.ci_class AS child_class FROM ci_relationships r
                        JOIN cis p ON p.id = r.parent_id JOIN cis c ON c.id = r.child_id""")


def impacted_by(ci_id):
    """
    Impact analysis: everything that depends on this CI, directly or indirectly.
    Walks the relationship graph upwards (child → parent) - a breadth-first search.
    """
    rels = get_relationships()
    seen, queue = set(), [int(ci_id)]
    while queue:
        current = queue.pop(0)
        for parent in rels[rels["child_id"] == current]["parent_id"]:
            if parent not in seen:
                seen.add(int(parent))
                queue.append(int(parent))
    return seen


def depends_on(ci_id):
    """Everything this CI needs to work (walks downwards)."""
    rels = get_relationships()
    seen, queue = set(), [int(ci_id)]
    while queue:
        current = queue.pop(0)
        for child in rels[rels["parent_id"] == current]["child_id"]:
            if child not in seen:
                seen.add(int(child))
                queue.append(int(child))
    return seen


# ===========================================================================
# Approvals
# ===========================================================================
def request_approvals(entity, entity_id, approvers, actor, at=None):
    at = at or rules.now()
    labels = {"change": rules.number("change", entity_id), "ritm": rules.number("ritm", entity_id)}
    for person in approvers:
        run_action("INSERT INTO approvals (entity, entity_id, approver, created_at) VALUES (?, ?, ?, ?)",
                   (entity, entity_id, person, to_text(at)))
        notify(person, f"Approval needed: {labels[entity]}", "Open My approvals to approve or reject.",
               entity, entity_id, at)
    log_activity(entity, entity_id, actor, "approval", "Approval requested from " + ", ".join(approvers), at)


def get_approvals(entity=None, entity_id=None, approver=None, state=None):
    sql, params = "SELECT * FROM approvals WHERE 1 = 1", []
    for col, val in (("entity", entity), ("entity_id", entity_id), ("approver", approver), ("state", state)):
        if val is not None:
            sql += f" AND {col} = ?"
            params.append(val)
    return dates(run_query(sql + " ORDER BY created_at DESC, id DESC", tuple(params)), "created_at", "decided_at")


def decide(approval_id, decision, actor, comments="", at=None):
    """
    Approve or reject one approval, then check the whole set:
      any rejection          -> the record is rejected
      everyone has approved  -> the record moves on (change → Scheduled, RITM → Fulfilment)
    """
    at = at or rules.now()
    a = run_query("SELECT * FROM approvals WHERE id = ?", (approval_id,)).iloc[0]
    on_behalf = "" if actor == a["approver"] else f" (on behalf of {a['approver']})"
    run_action("UPDATE approvals SET state = ?, comments = ?, decided_at = ? WHERE id = ?",
               (decision, comments, to_text(at), approval_id))
    entity, entity_id = a["entity"], int(a["entity_id"])
    log_activity(entity, entity_id, actor, "approval",
                 f"{decision} by {a['approver']}{on_behalf}" + (f": {comments}" if comments else ""), at)

    states = get_approvals(entity, entity_id)["state"]
    if decision == "Rejected":
        run_action("UPDATE approvals SET state = 'No longer required' WHERE entity = ? AND entity_id = ? "
                   "AND state = 'Requested'", (entity, entity_id))
        (_change_rejected if entity == "change" else _ritm_rejected)(entity_id, actor, at)
    elif (states == "Approved").all():
        (_change_approved if entity == "change" else _ritm_approved)(entity_id, actor, at)


# ===========================================================================
# Problem management
# ===========================================================================
def get_problems():
    return dates(run_query("SELECT * FROM problems ORDER BY id"), "created_at", "updated_at", "resolved_at")


def get_problem(problem_id):
    df = get_problems()
    df = df[df["id"] == int(problem_id)]
    return None if df.empty else clean(df.iloc[0])


def add_problem(title, description, priority, group, actor, ci_id=None, at=None, incident_ids=()):
    at = at or rules.now()
    pid = run_action("""INSERT INTO problems (title, description, priority, assignment_group, ci_id, created_at,
                        updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                     (title, description, priority, group, ci_id, to_text(at), to_text(at)))
    log_activity("problem", pid, actor, "created", f"Problem logged ({priority}) for {group}", at)
    for inc in incident_ids:
        link_incident_to_problem(int(inc), pid, actor, at)
    return pid


def link_incident_to_problem(ticket_id, problem_id, actor, at=None):
    db.update_ticket(ticket_id, actor, at=at, problem_id=problem_id)
    log_activity("problem", problem_id, actor, "note", f"Linked incident {db.ticket_number(ticket_id)}", at)


def update_problem(problem_id, actor, at=None, **changes):
    """
    Business rules:
      - Resolved → every linked open incident is resolved too ('Solved (permanently)')
      - known_error ticked → logged as a Known Error
    """
    at = at or rules.now()
    current = run_query("SELECT * FROM problems WHERE id = ?", (problem_id,)).iloc[0]
    new = {k: v for k, v in changes.items() if not (current[k] == v or (pd.isna(current[k]) and v in (None, "")))}
    if not new:
        return False
    if new.get("state") == "Resolved":
        new["resolved_at"] = to_text(at)
    new["updated_at"] = to_text(at)
    run_action(f"UPDATE problems SET {', '.join(f'{k} = ?' for k in new)} WHERE id = ?", (*new.values(), problem_id))
    labels = {"state": "State", "assigned_to": "Assigned to", "assignment_group": "Assignment group",
              "priority": "Priority"}
    for k, label in labels.items():
        if k in new:
            log_activity("problem", problem_id, actor, "status", f"{label}: {current[k]} → {new[k]}", at)
    for k, label in (("root_cause", "Root cause"), ("workaround", "Workaround"), ("fix_notes", "Fix")):
        if k in new and new[k]:
            log_activity("problem", problem_id, actor, "note", f"{label} updated: {new[k]}", at)
    if "known_error" in new:
        log_activity("problem", problem_id, actor, "status",
                     "Marked as a Known Error" if new["known_error"] else "Known Error flag removed", at)
    if new.get("state") == "Resolved":
        number = rules.number("problem", problem_id)
        linked = run_query("SELECT id FROM tickets WHERE problem_id = ? AND status IN ('New','In Progress','On Hold')",
                           (problem_id,))
        for tid in linked["id"]:
            db.add_ticket_note(int(tid), actor, f"Root cause fixed under {number}. Resolving.", kind="resolution", at=at)
            db.update_ticket(int(tid), actor, at=at, status="Resolved", close_code="Solved (permanently)")
    return True


def publish_known_error_article(problem_id, actor):
    p = get_problem(problem_id)
    body = (f"**Symptoms**\n\n{p.description or p.title}\n\n**Cause**\n\n{p.root_cause or 'Under investigation.'}"
            f"\n\n**Workaround**\n\n{p.workaround or 'None yet.'}\n\n_Source: {rules.number('problem', problem_id)}_")
    kb_id = add_article(f"Known error: {p.title}", "Known error", body, actor, state="Published",
                        ci_id=None if pd.isna(p.ci_id) else int(p.ci_id))
    update_problem(problem_id, actor, kb_id=kb_id, known_error=1)
    return kb_id


# ===========================================================================
# Change management
# ===========================================================================
def get_changes():
    return dates(run_query("SELECT * FROM changes ORDER BY id"), "planned_start", "planned_end", "actual_start",
                 "actual_end", "created_at", "updated_at")


def get_change(change_id):
    df = get_changes()
    df = df[df["id"] == int(change_id)]
    return None if df.empty else clean(df.iloc[0])


def add_change(title, description, change_type, group, requested_by, planned_start, planned_end, actor,
               ci_id=None, risk_score=0, justification="", implementation_plan="", backout_plan="", test_plan="",
               problem_id=None, impact="Low", at=None):
    at = at or rules.now()
    risk = rules.risk_from_score(risk_score) if change_type != "Standard" else "Low"
    cid = run_action(
        """INSERT INTO changes (title, description, change_type, risk, risk_score, impact, assignment_group,
           requested_by, ci_id, problem_id, planned_start, planned_end, justification, implementation_plan,
           backout_plan, test_plan, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (title, description, change_type, risk, risk_score, impact, group, requested_by, ci_id, problem_id,
         to_text(planned_start), to_text(planned_end), justification, implementation_plan, backout_plan, test_plan,
         to_text(at), to_text(at)))
    log_activity("change", cid, actor, "created", f"{change_type} change raised · risk {risk} (score {risk_score})", at)
    if problem_id:
        update_problem(int(problem_id), actor, at=at, change_id=cid)
    return cid


def change_conflicts(change):
    """Conflict detection: other open changes on the same CI at overlapping times, and freeze windows."""
    issues = []
    if pd.isna(change.planned_start) or pd.isna(change.planned_end):
        return ["No planned window set"]
    others = get_changes()
    others = others[(others["id"] != change.id) & others["state"].isin(rules.CHANGE_OPEN) &
                    (others["ci_id"] == change.ci_id) & (others["planned_start"] < change.planned_end) &
                    (others["planned_end"] > change.planned_start)]
    for o in others.itertuples():
        issues.append(f"Overlaps {rules.number('change', o.id)} ({o.title}) on the same CI")
    reason = rules.blackout_reason(change.planned_start, change.planned_end)
    if reason:
        issues.append(reason)
    return issues


def move_change(change_id, actor, at=None, close_code=None, close_notes=None):
    """
    Move a change to its next state, following the state model for its type.
    Business rules:
      - entering Authorize → approvals requested from the CAB (or ECAB for emergencies)
      - entering Implement → actual start recorded
      - entering Review → actual end recorded
      - entering Closed → close code required
    """
    at = at or rules.now()
    c = get_change(change_id)
    target = rules.next_change_state(c.change_type, c.state)
    if not target:
        return None
    fields = {"state": target, "updated_at": to_text(at)}
    if target == "Implement":
        fields["actual_start"] = to_text(at)
    if target == "Review":
        fields["actual_end"] = to_text(at)
    if target == "Closed":
        fields.update(close_code=close_code, close_notes=close_notes)
    run_action(f"UPDATE changes SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", (*fields.values(), change_id))
    log_activity("change", change_id, actor, "status", f"State: {c.state} → {target}"
                 + (f" · {close_code}" if close_code else ""), at)
    if target == "Authorize":
        approvers = rules.ECAB_MEMBERS if c.change_type == "Emergency" else rules.CAB_MEMBERS
        request_approvals("change", change_id, approvers, actor, at)
    if target in ("Scheduled", "Closed"):
        notify(c.requested_by, f"{rules.number('change', change_id)} is now {target}", c.title, "change", change_id, at)
    return target


def _change_approved(change_id, actor, at):
    run_action("UPDATE changes SET state = 'Scheduled', updated_at = ? WHERE id = ?", (to_text(at), change_id))
    log_activity("change", change_id, actor, "status", "All approvals received. State: Authorize → Scheduled", at)
    c = get_change(change_id)
    notify(c.requested_by, f"{rules.number('change', change_id)} approved and scheduled", c.title, "change", change_id, at)


def _change_rejected(change_id, actor, at):
    run_action("UPDATE changes SET state = 'Canceled', updated_at = ? WHERE id = ?", (to_text(at), change_id))
    log_activity("change", change_id, actor, "status", "Rejected by the CAB. State: Authorize → Canceled", at)
    c = get_change(change_id)
    notify(c.requested_by, f"{rules.number('change', change_id)} was rejected", c.title, "change", change_id, at)


def cancel_change(change_id, actor, reason):
    c = get_change(change_id)
    run_action("UPDATE changes SET state = 'Canceled', updated_at = ? WHERE id = ?", (to_text(rules.now()), change_id))
    run_action("UPDATE approvals SET state = 'No longer required' WHERE entity = 'change' AND entity_id = ? "
               "AND state = 'Requested'", (change_id,))
    log_activity("change", change_id, actor, "status", f"State: {c.state} → Canceled · {reason}")


def update_change(change_id, actor, **fields):
    c = run_query("SELECT * FROM changes WHERE id = ?", (change_id,)).iloc[0]
    new = {k: (to_text(v) if hasattr(v, "strftime") else v) for k, v in fields.items()}
    new = {k: v for k, v in new.items() if not (c[k] == v or (pd.isna(c[k]) and v in (None, "")))}
    if not new:
        return False
    if "risk_score" in new:
        new["risk"] = rules.risk_from_score(int(new["risk_score"]))
    new["updated_at"] = to_text(rules.now())
    run_action(f"UPDATE changes SET {', '.join(f'{k} = ?' for k in new)} WHERE id = ?", (*new.values(), change_id))
    for k in new:
        if k not in ("updated_at",):
            log_activity("change", change_id, actor, "note", f"{k.replace('_', ' ').capitalize()} updated")
    return True


# ===========================================================================
# Service catalog and requests
# ===========================================================================
def load_catalog():
    for item in rules.CATALOG:
        run_action(
            """INSERT INTO catalog_items (name, category, icon, description, price, delivery_days, needs_approval,
               variables, tasks, creates_asset) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (item["name"], item["category"], item["icon"], item["description"], item["price"], item["days"],
             int(item["approval"]), json.dumps(item["variables"]), json.dumps(item["tasks"]),
             json.dumps(item["creates_asset"]) if item["creates_asset"] else None))


def get_catalog(active_only=True):
    df = run_query("SELECT * FROM catalog_items" + (" WHERE active = 1" if active_only else "") + " ORDER BY category, name")
    df["variables"] = df["variables"].map(json.loads)
    df["tasks"] = df["tasks"].map(json.loads)
    return df


def add_catalog_item(name, category, icon, description, price, days, approval, variables, tasks, actor):
    item_id = run_action(
        """INSERT INTO catalog_items (name, category, icon, description, price, delivery_days, needs_approval,
           variables, tasks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, category, icon, description, price, days, int(approval), json.dumps(variables), json.dumps(tasks)))
    log_activity("catalog", item_id, actor, "created", f"Catalog item '{name}' published")
    return item_id


def set_catalog_active(item_id, active, actor):
    run_action("UPDATE catalog_items SET active = ? WHERE id = ?", (int(active), item_id))
    log_activity("catalog", item_id, actor, "status", "Activated" if active else "Deactivated")


RITM_SQL = """
    SELECT ri.*, r.requested_for, r.opened_by, c.name AS item_name, c.icon, c.category, c.needs_approval,
           c.creates_asset, c.tasks AS task_template
    FROM request_items ri JOIN requests r ON r.id = ri.request_id JOIN catalog_items c ON c.id = ri.item_id
"""


def get_ritms():
    df = dates(run_query(RITM_SQL + " ORDER BY ri.id"), "due_at", "created_at", "updated_at", "closed_at")
    df["answers"] = df["answers"].map(json.loads)
    return df


def get_ritm(ritm_id):
    df = get_ritms()
    df = df[df["id"] == int(ritm_id)]
    return None if df.empty else clean(df.iloc[0])


def submit_request(item_id, requested_for, opened_by, answers, at=None):
    """
    Order from the catalog. Creates REQ + RITM, then the 'workflow' starts:
      needs approval → approval sent to the requested-for person's manager
      no approval (or no manager) → first fulfilment task created straight away
    """
    at = at or rules.now()
    item = run_query("SELECT * FROM catalog_items WHERE id = ?", (item_id,)).iloc[0]
    req_id = run_action("INSERT INTO requests (requested_for, opened_by, created_at) VALUES (?, ?, ?)",
                        (requested_for, opened_by, to_text(at)))
    ritm_id = run_action(
        """INSERT INTO request_items (request_id, item_id, answers, state, price, due_at, created_at, updated_at)
           VALUES (?, ?, ?, 'Fulfilment', ?, ?, ?, ?)""",
        (req_id, item_id, json.dumps(answers), item["price"], to_text(at + timedelta(days=int(item["delivery_days"]) or 0.5)),
         to_text(at), to_text(at)))
    number = rules.number("ritm", ritm_id)
    log_activity("ritm", ritm_id, opened_by, "created",
                 f"{item['name']} ordered for {requested_for} ({rules.number('request', req_id)})", at)
    notify(requested_for, f"{number} received: {item['name']}", "We'll keep you updated as it moves along.",
           "ritm", ritm_id, at)

    person = db.get_person(requested_for)
    manager = None if person is None else person["manager"]
    if item["needs_approval"] and manager and manager != opened_by:
        run_action("UPDATE request_items SET state = 'Waiting for approval' WHERE id = ?", (ritm_id,))
        request_approvals("ritm", ritm_id, [manager], "Workflow", at)
    else:
        why = "No approval needed for this item" if not item["needs_approval"] else (
            "Approval skipped: ordered by the manager" if manager == opened_by else "Approval skipped: no manager")
        log_activity("ritm", ritm_id, "Workflow", "approval", why, at)
        _create_next_task(ritm_id, at)
    return req_id, ritm_id


def _create_next_task(ritm_id, at):
    """Fulfilment tasks run one after another, like steps in a workflow."""
    template = json.loads(run_query("SELECT c.tasks FROM request_items ri JOIN catalog_items c ON c.id = ri.item_id "
                                    "WHERE ri.id = ?", (ritm_id,))["tasks"][0])
    done = run_query("SELECT COUNT(*) AS n FROM catalog_tasks WHERE ritm_id = ?", (ritm_id,))["n"][0]
    if done >= len(template):
        return None
    title, group = template[done]
    task_id = run_action("""INSERT INTO catalog_tasks (ritm_id, step, title, assignment_group, created_at)
                            VALUES (?, ?, ?, ?, ?)""", (ritm_id, int(done) + 1, title, group, to_text(at)))
    log_activity("ritm", ritm_id, "Workflow", "task", f"{rules.number('task', task_id)} created for {group}: {title}", at)
    return task_id


def _ritm_approved(ritm_id, actor, at):
    run_action("UPDATE request_items SET state = 'Fulfilment', updated_at = ? WHERE id = ?", (to_text(at), ritm_id))
    log_activity("ritm", ritm_id, actor, "status", "Approved. Stage: Waiting for approval → Fulfilment", at)
    r = get_ritm(ritm_id)
    notify(r.requested_for, f"{rules.number('ritm', ritm_id)} approved", f"{r.item_name} is now being fulfilled.",
           "ritm", ritm_id, at)
    _create_next_task(ritm_id, at)


def _ritm_rejected(ritm_id, actor, at):
    run_action("UPDATE request_items SET state = 'Rejected', closed_at = ?, updated_at = ? WHERE id = ?",
               (to_text(at), to_text(at), ritm_id))
    r = get_ritm(ritm_id)
    run_action("UPDATE requests SET state = 'Closed', closed_at = ? WHERE id = ?", (to_text(at), int(r.request_id)))
    log_activity("ritm", ritm_id, actor, "status", "Rejected. Request closed.", at)
    notify(r.requested_for, f"{rules.number('ritm', ritm_id)} was not approved", r.item_name, "ritm", ritm_id, at)


def get_catalog_tasks():
    return dates(run_query("""SELECT t.*, ri.request_id, r.requested_for, c.name AS item_name FROM catalog_tasks t
                              JOIN request_items ri ON ri.id = t.ritm_id JOIN requests r ON r.id = ri.request_id
                              JOIN catalog_items c ON c.id = ri.item_id ORDER BY t.id"""), "created_at", "closed_at")


def update_task(task_id, actor, at=None, state=None, assigned_to=None):
    """
    Business rule: when a task is closed, create the next one. When the last one closes,
    the RITM is Completed, the REQ is closed and (for hardware/licences) an asset is
    created and assigned to the person, so the CMDB/asset register stays accurate.
    """
    at = at or rules.now()
    t = run_query("SELECT * FROM catalog_tasks WHERE id = ?", (task_id,)).iloc[0]
    ritm_id = int(t["ritm_id"])
    if assigned_to and assigned_to != t["assigned_to"]:
        run_action("UPDATE catalog_tasks SET assigned_to = ? WHERE id = ?", (assigned_to, task_id))
        log_activity("ritm", ritm_id, actor, "assigned", f"{rules.number('task', task_id)} assigned to {assigned_to}", at)
    if state and state != t["state"]:
        closed = state.startswith("Closed")
        run_action("UPDATE catalog_tasks SET state = ?, closed_at = ? WHERE id = ?",
                   (state, to_text(at) if closed else None, task_id))
        log_activity("ritm", ritm_id, actor, "task", f"{rules.number('task', task_id)}: {t['state']} → {state}", at)
        if closed and _create_next_task(ritm_id, at) is None:
            _complete_ritm(ritm_id, actor, at)


def _complete_ritm(ritm_id, actor, at):
    r = get_ritm(ritm_id)
    asset_id = None
    if isinstance(r.creates_asset, str) and r.creates_asset:
        asset_type, answer_field = json.loads(r.creates_asset)
        model = r.answers.get(answer_field, asset_type)
        asset_id, tag = db.add_asset(asset_type, model, r.requested_for, "In use", at, actor=actor, at=at,
                                     note=f"Created by {rules.number('ritm', ritm_id)}")
        log_activity("ritm", ritm_id, "Workflow", "status", f"Asset {tag} created and assigned to {r.requested_for}", at)
    run_action("UPDATE request_items SET state = 'Completed', closed_at = ?, updated_at = ?, asset_id = ? WHERE id = ?",
               (to_text(at), to_text(at), asset_id, ritm_id))
    run_action("UPDATE requests SET state = 'Closed', closed_at = ? WHERE id = ?", (to_text(at), int(r.request_id)))
    log_activity("ritm", ritm_id, "Workflow", "completed", "All tasks closed. Stage: Fulfilment → Completed 🎉", at)
    notify(r.requested_for, f"{rules.number('ritm', ritm_id)} completed", f"Your {r.item_name} is ready.", "ritm", ritm_id, at)


def cancel_ritm(ritm_id, actor):
    at = rules.now()
    r = get_ritm(ritm_id)
    run_action("UPDATE request_items SET state = 'Cancelled', closed_at = ?, updated_at = ? WHERE id = ?",
               (to_text(at), to_text(at), ritm_id))
    run_action("UPDATE catalog_tasks SET state = 'Closed Skipped', closed_at = ? WHERE ritm_id = ? "
               "AND state IN ('Open','Work in Progress')", (to_text(at), ritm_id))
    run_action("UPDATE approvals SET state = 'No longer required' WHERE entity = 'ritm' AND entity_id = ? "
               "AND state = 'Requested'", (ritm_id,))
    run_action("UPDATE requests SET state = 'Closed', closed_at = ? WHERE id = ?", (to_text(at), int(r.request_id)))
    log_activity("ritm", ritm_id, actor, "status", "Cancelled by the requester")


# ===========================================================================
# Knowledge
# ===========================================================================
def kb_number(kb_id):
    return rules.number("kb", kb_id)


def get_articles(published_only=False):
    sql = "SELECT * FROM kb_articles" + (" WHERE state = 'Published'" if published_only else "") + " ORDER BY id"
    return dates(run_query(sql), "created_at", "updated_at")


def get_article(kb_id):
    df = dates(run_query("SELECT * FROM kb_articles WHERE id = ?", (int(kb_id),)), "created_at", "updated_at")
    return None if df.empty else clean(df.iloc[0])


def add_article(title, category, body, author, state="Draft", ci_id=None, at=None, views=0, yes=0, no=0):
    at = at or rules.now()
    kb_id = run_action("""INSERT INTO kb_articles (title, category, body, state, author, ci_id, views, helpful_yes,
                          helpful_no, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (title, category, body, state, author, ci_id, views, yes, no, to_text(at), to_text(at)))
    log_activity("kb", kb_id, author, "created", f"Article created as {state}", at)
    return kb_id


def update_article(kb_id, actor, **fields):
    a = get_article(kb_id)
    new = {k: v for k, v in fields.items() if a[k] != v}
    if not new:
        return False
    new["updated_at"] = to_text(rules.now())
    run_action(f"UPDATE kb_articles SET {', '.join(f'{k} = ?' for k in new)} WHERE id = ?", (*new.values(), kb_id))
    if "state" in new:
        log_activity("kb", kb_id, actor, "status", f"State: {a.state} → {new['state']}")
        if new["state"] == "Review":
            for admin in rules.ADMINS:
                notify(admin, f"{kb_number(kb_id)} ready for review", a.title, "kb", kb_id)
        if new["state"] == "Published":
            notify(a.author, f"{kb_number(kb_id)} published", a.title, "kb", kb_id)
    if "body" in new or "title" in new:
        log_activity("kb", kb_id, actor, "note", "Content edited")
    return True


def record_view(kb_id):
    run_action("UPDATE kb_articles SET views = views + 1 WHERE id = ?", (kb_id,))


def rate_article(kb_id, helpful, actor):
    run_action(f"UPDATE kb_articles SET {'helpful_yes' if helpful else 'helpful_no'} = "
               f"{'helpful_yes' if helpful else 'helpful_no'} + 1 WHERE id = ?", (kb_id,))
    log_activity("kb", kb_id, actor, "note", "Rated helpful 👍" if helpful else "Rated not helpful 👎")


STOP_WORDS = {"the", "and", "for", "not", "can", "cant", "with", "my", "our", "from", "this", "that", "keeps",
              "after", "when", "have", "has", "isn", "won", "doesn", "getting", "since", "into", "out"}


def suggest_articles(text, limit=3):
    """
    Knowledge deflection: suggest published articles that match what the user typed.
    Score = 3 points per word found in the title + 1 per word found in the body.
    """
    words = {w.strip(".,!?:;()'\"") for w in text.lower().replace("'", " ").split()}
    words = {w for w in words if len(w) >= 3 and w not in STOP_WORDS}
    if not words:
        return pd.DataFrame()
    arts = get_articles(published_only=True)
    title, body = arts["title"].str.lower(), arts["body"].str.lower()
    arts["score"] = [sum(3 * (w in t) + (w in b) for w in words) for t, b in zip(title, body)]
    return arts[arts["score"] >= 3].sort_values(["score", "views"], ascending=False).head(limit)


# ===========================================================================
# Global search
# ===========================================================================
def search(text):
    """Search every module. A record number (INC0010003) jumps straight to that record."""
    text = text.strip()
    hits = []
    if not text:
        return pd.DataFrame(columns=["kind", "id", "number", "title", "state"])
    like = f"%{text}%"
    parsed = rules.parse_number(text)
    sources = [
        ("incident", "SELECT id, title, status AS state FROM tickets WHERE title LIKE ? OR description LIKE ? OR requester LIKE ?", 3),
        ("problem", "SELECT id, title, state FROM problems WHERE title LIKE ? OR description LIKE ? OR root_cause LIKE ?", 3),
        ("change", "SELECT id, title, state FROM changes WHERE title LIKE ? OR description LIKE ? OR requested_by LIKE ?", 3),
        ("kb", "SELECT id, title, state FROM kb_articles WHERE title LIKE ? OR body LIKE ?", 2),
        ("ci", "SELECT id, name AS title, status AS state FROM cis WHERE name LIKE ? OR description LIKE ?", 2),
        ("asset", "SELECT id, asset_tag || ' · ' || model AS title, status AS state FROM assets "
                  "WHERE asset_tag LIKE ? OR model LIKE ? OR assigned_to LIKE ?", 3),
        ("person", "SELECT name AS id, name AS title, department AS state FROM staff WHERE name LIKE ?", 1),
    ]
    for kind, sql, n in sources:
        for r in run_query(sql, (like,) * n).itertuples():
            hits.append((kind, r.id, r.title, r.state))
    for r in get_ritms().itertuples():
        if text.lower() in (r.item_name + " " + r.requested_for).lower():
            hits.append(("ritm", r.id, f"{r.item_name} for {r.requested_for}", r.state))
    if parsed:
        kind, rid = parsed
        if kind == "task":
            found = run_query("SELECT ritm_id FROM catalog_tasks WHERE id = ?", (rid,))
            kind, rid = ("ritm", int(found["ritm_id"][0])) if not found.empty else (None, None)
        elif kind == "request":
            found = run_query("SELECT id FROM request_items WHERE request_id = ?", (rid,))
            kind, rid = ("ritm", int(found["id"][0])) if not found.empty else (None, None)
        if kind:
            hits.insert(0, (kind, rid, "Exact number match", ""))
    df = pd.DataFrame(hits, columns=["kind", "id", "title", "state"])
    names = {"incident": "incident", "problem": "problem", "change": "change", "kb": "kb", "ritm": "ritm", "task": "task"}
    df["number"] = [rules.number(names[k], i) if k in names else (i if k == "person" else "")
                    for k, i in zip(df["kind"], df["id"])]
    return df.drop_duplicates(["kind", "id"])


# ===========================================================================
# Reports: one flat table per source, with friendly column names
# ===========================================================================
REPORT_SOURCES = {
    "Incidents": ["Priority", "State", "Category", "Assignment group", "Assigned to", "Channel", "SLA",
                  "Configuration item", "Created (week)"],
    "Problems": ["Priority", "State", "Assignment group", "Known error"],
    "Changes": ["Type", "State", "Risk", "Assignment group", "Close code"],
    "Requested items": ["Item", "Stage", "Category", "Requested for"],
    "Knowledge": ["Category", "State", "Author"],
}


def report_data(source):
    cis = dict(zip(get_cis()["id"], get_cis()["name"]))
    if source == "Incidents":
        t = db.tickets_with_sla()
        return pd.DataFrame({
            "Priority": t["priority"], "State": t["status"], "Category": t["category"],
            "Assignment group": t["assignment_group"], "Assigned to": t["assigned_to"], "Channel": t["channel"],
            "SLA": t["sla"], "Configuration item": t["ci_id"].map(cis).fillna("(none)"),
            "Created (week)": t["created_at"].dt.to_period("W").dt.start_time.dt.strftime("%d %b"),
            "_open": t["status"].isin(rules.OPEN_STATUSES)})
    if source == "Problems":
        p = get_problems()
        return pd.DataFrame({"Priority": p["priority"], "State": p["state"], "Assignment group": p["assignment_group"],
                             "Known error": p["known_error"].map({1: "Yes", 0: "No"}),
                             "_open": p["state"].isin(rules.PROBLEM_OPEN)})
    if source == "Changes":
        c = get_changes()
        return pd.DataFrame({"Type": c["change_type"], "State": c["state"], "Risk": c["risk"],
                             "Assignment group": c["assignment_group"], "Close code": c["close_code"].fillna("(open)"),
                             "_open": c["state"].isin(rules.CHANGE_OPEN)})
    if source == "Requested items":
        r = get_ritms()
        return pd.DataFrame({"Item": r["item_name"], "Stage": r["state"], "Category": r["category"],
                             "Requested for": r["requested_for"], "_open": r["state"].isin(rules.RITM_OPEN)})
    a = get_articles()
    return pd.DataFrame({"Category": a["category"], "State": a["state"], "Author": a["author"],
                         "_open": a["state"] != "Retired"})


def get_saved_reports():
    return run_query("SELECT * FROM saved_reports ORDER BY id")


def save_report(name, source, group_by, stack_by, chart, open_only, owner):
    run_action("""INSERT INTO saved_reports (name, source, group_by, stack_by, chart, open_only, owner, created_at)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
               (name, source, group_by, stack_by, chart, int(open_only), owner, to_text(rules.now())))


def delete_report(report_id):
    run_action("DELETE FROM saved_reports WHERE id = ?", (report_id,))
