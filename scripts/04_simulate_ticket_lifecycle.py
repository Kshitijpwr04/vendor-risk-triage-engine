"""
Demo enrichment: simulate a realistic ticket lifecycle distribution on top
of the tickets scripts/03_detect_gaps_and_score.py just generated (every
ticket there starts as status "open" -- that's the actual, correct state of
a freshly-detected finding).

Deterministic per ticket_id (stable md5 hash), not random per run, so
re-running this script produces the same distribution and resolution log
text every time. Run this AFTER scripts/03 any time tickets.json is
regenerated -- it overwrites data/processed/tickets.json in place, adding
"status" (redistributed) and "resolution_log" (for any non-open ticket) on
top of every field script 03 already wrote.

Output: data/processed/tickets.json (overwritten in place)
"""

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

PROCESSED_DIR = Path(__file__).parent.parent / "data" / "processed"

# Cumulative percentage buckets out of 100, in this exact order.
STATUS_DISTRIBUTION = [
    ("open", 60),
    ("under_review", 15),
    ("remediation_plan_agreed", 10),
    ("remediation_in_progress", 8),
    ("verified_closed", 5),
    ("risk_accepted", 2),
]

EVIDENCE_REQUEST_TEMPLATES = [
    "Requested evidence from {vendor} covering {control_area} to substantiate remediation of the flagged gap ({finding})",
    "Sent an evidence request to {vendor}'s security contact for {control_area}; asked for documentation addressing: {finding}",
    "Opened an evidence request with {vendor} regarding {control_area}.",
]

AWAITING_TEMPLATES = [
    "No response received yet from {vendor}; tracking against the {sla}-day SLA.",
    "{vendor} acknowledged the request; formal response still pending against the {sla}-day SLA.",
    "Following up with {vendor} as the {sla}-day SLA window progresses.",
]

PLAN_AGREED_TEMPLATES = [
    "{vendor} proposed a remediation plan: {remediation} Plan reviewed and accepted.",
    "Received and accepted {vendor}'s remediation proposal: {remediation}",
    "{vendor} committed to the following fix: {remediation} Plan accepted, target date set.",
]

IN_PROGRESS_TEMPLATES = [
    "{vendor} confirmed remediation work has started on: {remediation} Follow-up evidence requested to verify completion.",
    "Implementation underway per {vendor}'s accepted plan. Requested interim evidence of progress.",
    "{vendor} reports the fix is in progress. Follow-up evidence requested before closure.",
]

CLOSED_TEMPLATES = [
    "{vendor} provided evidence confirming the fix was implemented. Reviewed and verified -- closing ticket.",
    "Verification evidence received from {vendor} confirming remediation of: {finding} Ticket closed.",
    "{vendor}'s remediation confirmed via submitted evidence. Reviewed, verified, and closed.",
]

RISK_ACCEPTED_REASON_TEMPLATES = [
    "legacy system dependencies preventing a near-term fix",
    "budget and roadmap constraints pushing remediation beyond this cycle",
    "a planned platform migration expected to resolve the gap indirectly",
    "contractual limitations with an upstream subcontractor",
]

RISK_ACCEPTED_TEMPLATES = [
    "{vendor} unable to remediate within the {sla}-day SLA, citing {reason}.",
    "{vendor} confirmed remediation is not feasible within the SLA window due to {reason}.",
]

RISK_ACCEPTANCE_DECISION_TEMPLATES = [
    "Residual risk formally accepted for this {severity}-severity {control_area} gap; documented and signed off.",
    "Risk acceptance approved for this {severity}-severity finding ({control_area}); rationale documented for the audit trail.",
]


def stable_int(*parts):
    digest = hashlib.md5("::".join(parts).encode()).hexdigest()
    return int(digest, 16)


def assign_status(ticket_id):
    bucket = stable_int(ticket_id, "status") % 100
    cumulative = 0
    for status, pct in STATUS_DISTRIBUTION:
        cumulative += pct
        if bucket < cumulative:
            return status
    return STATUS_DISTRIBUTION[-1][0]


def pick_template(ticket_id, tag, templates):
    idx = stable_int(ticket_id, tag) % len(templates)
    return templates[idx]


def day_gap(ticket_id, tag, lo, hi):
    return lo + stable_int(ticket_id, tag) % (hi - lo + 1)


def offset_date(date_str, days):
    d = datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=days)
    return d.strftime("%Y-%m-%d")


def control_area_short(control_area):
    return control_area.split(" (")[0]


def build_resolution_log(ticket, status):
    tid = ticket["ticket_id"]
    vendor = ticket["vendor_name"]
    control_area = control_area_short(ticket["control_area"])
    finding = ticket["finding_summary"]
    remediation = ticket["suggested_remediation"]
    severity = ticket["severity"]
    sla = ticket["sla_due_days"]

    log = []
    current_date = ticket["created_date"]

    def step(tag, templates, lo, hi, **fmt):
        nonlocal current_date
        current_date = offset_date(current_date, day_gap(tid, tag, lo, hi))
        text = pick_template(tid, tag, templates).format(**fmt)
        log.append({"date": current_date, "note": text})

    step("ev", EVIDENCE_REQUEST_TEMPLATES, 2, 5, vendor=vendor, control_area=control_area, finding=finding)

    if status == "under_review":
        step("aw", AWAITING_TEMPLATES, 3, 7, vendor=vendor, sla=sla)
        return log

    if status == "risk_accepted":
        reason = pick_template(tid, "reason", RISK_ACCEPTED_REASON_TEMPLATES)
        step("unable", RISK_ACCEPTED_TEMPLATES, 4, 9, vendor=vendor, sla=sla, reason=reason)
        step("accept", RISK_ACCEPTANCE_DECISION_TEMPLATES, 2, 5, severity=severity, control_area=control_area)
        return log

    step("plan", PLAN_AGREED_TEMPLATES, 3, 7, vendor=vendor, remediation=remediation)
    if status == "remediation_plan_agreed":
        return log

    step("progress", IN_PROGRESS_TEMPLATES, 3, 8, vendor=vendor, remediation=remediation)
    if status == "remediation_in_progress":
        return log

    step("closed", CLOSED_TEMPLATES, 3, 8, vendor=vendor, finding=finding)
    return log  # verified_closed


def main():
    tickets_path = PROCESSED_DIR / "tickets.json"
    with open(tickets_path) as f:
        tickets = json.load(f)

    counts = {}
    for t in tickets:
        status = assign_status(t["ticket_id"])
        t["status"] = status
        counts[status] = counts.get(status, 0) + 1
        if status == "open":
            t.pop("resolution_log", None)
        else:
            t["resolution_log"] = build_resolution_log(t, status)

    with open(tickets_path, "w") as f:
        json.dump(tickets, f, indent=2)

    print(f"Redistributed {len(tickets)} ticket statuses -> {tickets_path}")
    for status, pct in STATUS_DISTRIBUTION:
        n = counts.get(status, 0)
        print(f"  {status}: {n} ({n / len(tickets):.1%}, target ~{pct}%)")


if __name__ == "__main__":
    main()
