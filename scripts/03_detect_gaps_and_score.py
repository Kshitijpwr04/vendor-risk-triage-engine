"""
Phase 4: Pattern-based gap detection, deterministic severity scoring, and
ticket generation. Deliberately not an LLM call -- a fixed hedge/exception
phrase list plus one structural (profile-based) rule for Q6, so detection
has zero API dependency and is fully reproducible.

Reads: data/processed/questionnaire_responses.json, vendor_profiles.json,
       config/questionnaire.json, config/severity_rules.json
Writes: data/processed/tickets.json, batches/batch_<today>.json
"""

import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONFIG_DIR = ROOT / "config"
PROCESSED_DIR = ROOT / "data" / "processed"
BATCHES_DIR = ROOT / "batches"

HEDGE_PHRASES = [
    "does not currently", "not currently", "not yet", "predating",
    "still being transitioned", "planned for", "roadmap", "ad hoc basis",
    "has lapsed", "not yet in scope", "not currently obtain",
    "relies on network isolation", "currently rely on network isolation",
    "with the exception of",
]

# Separate numeric/structural rule for Q5: a stated notification timeline
# longer than 3 business days (the commonly-referenced 72-hour equivalent)
# is a finding on its own, independent of the hedge-phrase list.
BUSINESS_DAY_PATTERN = re.compile(r"(\d+)\s*business day", re.IGNORECASE)
BUSINESS_DAY_THRESHOLD = 3

SEVERITY_LEVELS = ["low", "medium", "high", "critical"]

# From batches/detection_methodology_notes.md's "Held-out validation" section:
# 1 of 5 independently-written gaps detected against a disjoint 40-vendor
# sample. Not computed by this script (the holdout run swaps in a different
# input file via scripts/generate_holdout_validation_set.py), so it's
# recorded here as a documented constant rather than derived at runtime.
DETECTOR_RECALL_HOLDOUT = 0.20

TOPIC_LABELS = {
    "Q1": "Access Control & Authentication",
    "Q2": "Encryption",
    "Q3": "Vulnerability Management",
    "Q4": "Logging & Monitoring",
    "Q5": "Incident Response",
    "Q6": "Third-Party Attestation",
    "Q7": "Data Retention & Disposal",
    "Q8": "Security Awareness Training",
    "Q9": "Physical Access Controls",
    "Q10": "Cross-Border Transfer / CDE Scope",
}

REMEDIATION = {
    "Q1": "Enforce MFA across all privileged/administrative accounts and eliminate shared accounts without individual attribution.",
    "Q2": "Extend encryption-at-rest and in-transit coverage to all environments, including backups and internal service-to-service traffic.",
    "Q3": "Document and commit to a formal vulnerability remediation SLA tied to severity.",
    "Q4": "Implement active monitoring and alerting on top of existing logging to enable timely incident detection.",
    "Q5": "Align breach notification timelines to the shortest applicable regulatory requirement and track the regulator-notification clock distinctly.",
    "Q6": "Obtain or renew a current SOC 2 Type II (or equivalent) attestation covering all in-scope production and DR environments.",
    "Q7": "Formalize secure data disposal with verifiable destruction certificates from the retention/disposal vendor.",
    "Q8": "Add role-specific security training for personnel with elevated production access.",
    "Q9": "Confirm and document physical access control evidence covering all facilities in scope.",
    "Q10": "Document and validate safeguards for cross-border data transfer or cardholder data environment scope boundaries.",
}


def load_json(path):
    with open(path) as f:
        return json.load(f)


def escalate(level):
    idx = SEVERITY_LEVELS.index(level)
    return SEVERITY_LEVELS[min(idx + 1, len(SEVERITY_LEVELS) - 1)]


def matched_hedge_phrases(answer_text):
    text_l = answer_text.lower()
    return [p for p in HEDGE_PHRASES if p in text_l]


def is_soc2_structural_gap(question_id, vendor):
    return question_id == "Q6" and vendor["soc2_status"] in ("no_report", "expired")


def business_day_violation(question_id, answer_text):
    """Return the stated day count if Q5's notification timeline exceeds the
    3-business-day (72-hour) threshold, else None."""
    if question_id != "Q5":
        return None
    match = BUSINESS_DAY_PATTERN.search(answer_text)
    if match and int(match.group(1)) > BUSINESS_DAY_THRESHOLD:
        return int(match.group(1))
    return None


def compute_severity(base_weight, vendor):
    severity = base_weight
    basis = [f"control weight: {base_weight}"]

    handles_sensitive = (
        vendor["handles_phi"] or vendor["handles_payment_data"] or vendor["handles_eu_personal_data"]
    )
    if handles_sensitive and severity in ("high", "critical"):
        escalated = escalate(severity)
        if escalated != severity:
            basis.append(f"vendor context escalation (handles sensitive data) -> {escalated}")
        severity = escalated
    else:
        basis.append("no vendor-context escalation")

    real_signal = (
        vendor["real_world_signal"]["hipaa_breach_match"] is not None
        or vendor["real_world_signal"]["gdpr_fine_match"] is not None
    )
    if real_signal:
        escalated = escalate(severity)
        if escalated != severity:
            basis.append(f"real-world signal bump (breach/fine match) -> {escalated}")
        severity = escalated
    else:
        basis.append("no real-world signal match")

    return severity, " + ".join(basis)


def build_control_area(question_id, question, vendor):
    control_ids = []
    for framework in vendor["applicable_frameworks"]:
        control_ids.extend(question["control_map"].get(framework, []))
    topic = TOPIC_LABELS.get(question_id, question_id)
    return f"{topic} ({', '.join(control_ids)})"


def build_finding_summary(question_id, matched_phrases, structural, day_violation, vendor):
    parts = []
    if matched_phrases:
        quoted = ", ".join(f'"{p}"' for p in matched_phrases)
        parts.append(
            f"Response for {question_id} contains hedging/exception language indicating an "
            f"incomplete or gapped control (matched: {quoted})."
        )
    if structural:
        parts.append(
            f"Vendor's SOC 2 status is '{vendor['soc2_status']}', indicating no current valid "
            "third-party attestation."
        )
    if day_violation is not None:
        parts.append(
            f"Stated breach notification timeline of {day_violation} business days exceeds the "
            "commonly-referenced 72-hour (3 business day) regulatory notification expectation."
        )
    return " ".join(parts)


def main():
    responses_data = load_json(PROCESSED_DIR / "questionnaire_responses.json")
    vendors = load_json(PROCESSED_DIR / "vendor_profiles.json")
    vendor_by_id = {v["vendor_id"]: v for v in vendors}
    questions = load_json(CONFIG_DIR / "questionnaire.json")["questions"]
    question_by_id = {q["id"]: q for q in questions}
    severity_rules = load_json(CONFIG_DIR / "severity_rules.json")
    sla_map = severity_rules["severity_to_sla_days"]
    status_lifecycle = [
        "open", "evidence_requested", "evidence_received", "under_review",
        "remediation_plan_agreed", "remediation_in_progress", "verified_closed",
        "risk_accepted",
    ]

    today = date.today().isoformat()

    tickets = []
    ticket_counter = 1
    vendor_finding_count = defaultdict(int)

    planted_pairs = set()
    flagged_pairs = set()
    detected_planted_pairs = set()
    structural_only_fp_pairs = set()
    unexpected_fp_pairs = set()

    for vendor_entry in responses_data:
        vid = vendor_entry["vendor_id"]
        vendor = vendor_by_id[vid]

        for resp in vendor_entry["responses"]:
            qid = resp["question_id"]
            answer = resp["answer"]
            is_planted = resp.get("planted_gap", False)

            if is_planted:
                planted_pairs.add((vid, qid))

            matched_phrases = matched_hedge_phrases(answer)
            structural = is_soc2_structural_gap(qid, vendor)
            day_violation = business_day_violation(qid, answer)
            flagged = bool(matched_phrases) or structural or day_violation is not None

            if not flagged:
                continue

            flagged_pairs.add((vid, qid))
            vendor_finding_count[vid] += 1

            if is_planted:
                detected_planted_pairs.add((vid, qid))
            elif structural:
                structural_only_fp_pairs.add((vid, qid))
            else:
                unexpected_fp_pairs.add((vid, qid))

            question = question_by_id[qid]
            base_weight = question["severity_weight"]
            severity, severity_basis = compute_severity(base_weight, vendor)

            ticket = {
                "ticket_id": f"TCK-{date.today().year}-{ticket_counter:04d}",
                "vendor_id": vid,
                "vendor_name": vendor["name"],
                "frameworks_affected": vendor["applicable_frameworks"],
                "control_area": build_control_area(qid, question, vendor),
                "question_id": qid,
                "finding_summary": build_finding_summary(qid, matched_phrases, structural, day_violation, vendor),
                "severity": severity,
                "severity_basis": severity_basis,
                "suggested_remediation": REMEDIATION[qid],
                "sla_due_days": sla_map[severity],
                "created_date": today,
                "status": "open",
                "status_lifecycle": status_lifecycle,
                "reviewed_by_human": False,
                "analyst_notes": "",
            }
            tickets.append(ticket)
            ticket_counter += 1

    with open(PROCESSED_DIR / "tickets.json", "w") as f:
        json.dump(tickets, f, indent=2)

    # ---- Evaluation against known planted-gap ground truth ----
    total_planted = len(planted_pairs)
    total_detected_planted = len(detected_planted_pairs)
    recall = total_detected_planted / total_planted if total_planted else 0.0
    missed_planted = sorted(planted_pairs - detected_planted_pairs)

    total_vendors = len(responses_data)
    flagged_vendor_ids = {vid for vid, _ in flagged_pairs}
    auto_cleared = total_vendors - len(flagged_vendor_ids)

    tickets_by_severity = defaultdict(int)
    for t in tickets:
        tickets_by_severity[t["severity"]] += 1

    baseline_hours = total_vendors * 15 / 60
    reviewed_hours = len(flagged_vendor_ids) * 15 / 60
    hours_saved = round(baseline_hours - reviewed_hours, 1)

    batch = {
        "dataset_used": {
            "vendor_profiles": "data/processed/vendor_profiles.json",
            "questionnaire_responses": "data/processed/questionnaire_responses.json",
            "vendor_count": total_vendors,
        },
        "vendors_processed": total_vendors,
        "auto_cleared": auto_cleared,
        "flagged": len(flagged_vendor_ids),
        "tickets_by_severity": dict(tickets_by_severity),
        "detection_recall_against_planted_gaps": {
            "planted_total": total_planted,
            "detected": total_detected_planted,
            "recall": round(recall, 4),
            "missed": [f"{vid}/{qid}" for vid, qid in missed_planted],
        },
        "estimated_manual_review_hours_saved": hours_saved,
        "detector_recall_known_examples": round(recall, 4),
        "detector_recall_holdout": DETECTOR_RECALL_HOLDOUT,
    }

    BATCHES_DIR.mkdir(parents=True, exist_ok=True)
    batch_path = BATCHES_DIR / f"batch_{today}.json"
    with open(batch_path, "w") as f:
        json.dump(batch, f, indent=2)

    import generate_batches_index
    generate_batches_index.main()

    # ---- Console summary ----
    print(f"Vendors processed: {total_vendors}")
    print(f"Total tickets/findings: {len(tickets)}")
    print(f"Tickets by severity: {dict(tickets_by_severity)}")
    print(f"Auto-cleared vendors (zero findings): {auto_cleared}")
    print(f"Flagged vendors: {len(flagged_vendor_ids)}")
    print()
    print(f"Planted gaps (ground truth): {total_planted}")
    print(f"Planted gaps correctly detected: {total_detected_planted}")
    print(f"Recall: {recall:.1%}")
    if missed_planted:
        print(f"Missed planted gaps: {[f'{vid}/{qid}' for vid, qid in missed_planted]}")
    print()
    print(f"Findings on non-planted responses (total): {len(flagged_pairs) - total_detected_planted}")
    print(f"  -- of which SOC2-structural (real, non-planted) findings: {len(structural_only_fp_pairs)}")
    print(f"  -- of which unexpected false alarms on otherwise-clean answers: {len(unexpected_fp_pairs)}")
    if unexpected_fp_pairs:
        print(f"     {[f'{vid}/{qid}' for vid, qid in sorted(unexpected_fp_pairs)]}")
    print()
    print(f"Estimated manual review hours saved: {hours_saved}")
    print(f"Tickets written -> {PROCESSED_DIR / 'tickets.json'}")
    print(f"Batch summary written -> {batch_path}")


if __name__ == "__main__":
    main()
