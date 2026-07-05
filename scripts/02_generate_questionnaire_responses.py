"""
Phase 3: Generate questionnaire responses per vendor.

Clean, compliant-sounding answers come from fixed templates (varied only by
vendor name / soc2_status / small deterministic numbers). A subset of vendors
gets exactly one deliberately planted control gap, selected per the rule in
config/planted_gaps_catalog.json, to serve as a known ground truth for
measuring detection accuracy in a later phase.

Output: data/processed/questionnaire_responses.json
"""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONFIG_DIR = ROOT / "config"
PROCESSED_DIR = ROOT / "data" / "processed"


def load_json(path):
    with open(path) as f:
        return json.load(f)


def vendor_suffix(vendor_id: str) -> int:
    return int(vendor_id.split("-")[-1])


def applicable_question_ids(vendor, questions):
    frameworks = set(vendor["applicable_frameworks"])
    return [q["id"] for q in questions if frameworks & set(q["control_map"].keys())]


def sla_days(suffix: int) -> int:
    return [10, 14, 21][suffix % 3]


def retention_years(suffix: int) -> int:
    return [3, 5, 7][suffix % 3]


def clean_answer(question_id: str, vendor: dict, suffix: int) -> str:
    name = vendor["name"]
    if question_id == "Q1":
        return (
            f"{name} enforces multi-factor authentication for all user accounts "
            "accessing production systems, integrated with our centralized identity "
            "provider. Access is role-based and reviewed on a quarterly basis."
        )
    if question_id == "Q2":
        return (
            "All data at rest is encrypted using AES-256, and data in transit is "
            "protected via TLS 1.2 or higher across all customer-facing and internal "
            "endpoints."
        )
    if question_id == "Q3":
        return (
            "We run continuous automated vulnerability scanning across our environment "
            f"and remediate critical findings within a defined {sla_days(suffix)}-day SLA."
        )
    if question_id == "Q4":
        return (
            "All access and administrative actions are logged centrally and retained "
            "for a minimum of 12 months, with automated alerting on anomalous access "
            "patterns."
        )
    if question_id == "Q5":
        return (
            "We maintain a documented incident response plan with defined roles and a "
            "breach notification process aligned to applicable regulatory timelines, "
            "including notification within 72 hours of confirmation where required."
        )
    if question_id == "Q6":
        status = vendor.get("soc2_status")
        if status == "has_report":
            return (
                "We maintain a current SOC 2 Type II report covering the full scope of "
                "our production environment, renewed annually with no material "
                "exceptions noted in the most recent audit period."
            )
        if status == "expired":
            return (
                "We previously maintained a SOC 2 Type II report; our most recent "
                "attestation has lapsed and we are in the process of renewing it with "
                "our audit firm."
            )
        return (
            "We do not currently maintain a formal third-party attestation such as "
            "SOC 2, though we follow internal security policies aligned to industry "
            "standards."
        )
    if question_id == "Q7":
        return (
            f"Data is retained according to a documented {retention_years(suffix)}-year "
            "retention schedule and securely disposed of using industry-standard "
            "destruction methods upon expiration."
        )
    if question_id == "Q8":
        return (
            "All employees complete mandatory security awareness training upon hire "
            "and annually thereafter, covering phishing, data handling, and acceptable "
            "use policies."
        )
    if question_id == "Q9":
        return (
            "Our infrastructure is hosted in cloud-provider-managed data centers with "
            "physical access controls including badge access, biometric verification, "
            "and 24/7 monitoring; we do not operate our own physical data center "
            "facilities."
        )
    if question_id == "Q10":
        return (
            "Personal data of EU data subjects is processed and stored within EU-based "
            "data centers where feasible; any cross-border transfers rely on Standard "
            "Contractual Clauses under GDPR Chapter V."
        )
    raise ValueError(f"No clean-answer template defined for {question_id}")


def select_planted_gap(applicable_qids, gap_options, suffix):
    """Apply planted_gaps_catalog.json's selection_rule exactly."""
    if suffix % 6 != 0:
        return None
    eligible = [g for g in gap_options if g["question_id"] in applicable_qids]
    if not eligible:
        return None
    idx = (suffix // 6) % len(eligible)
    return eligible[idx]


def build_responses(vendor, questions, gap_options):
    suffix = vendor_suffix(vendor["vendor_id"])
    qids = applicable_question_ids(vendor, questions)
    planted = select_planted_gap(qids, gap_options, suffix)

    responses = []
    for qid in qids:
        if planted and planted["question_id"] == qid:
            responses.append({
                "question_id": qid,
                "answer": planted["flawed_answer_snippet"],
                "planted_gap": True,
                "planted_gap_type": planted["gap_type"],
            })
        else:
            responses.append({
                "question_id": qid,
                "answer": clean_answer(qid, vendor, suffix),
                "planted_gap": False,
            })
    return responses, planted


def main():
    questions = load_json(CONFIG_DIR / "questionnaire.json")["questions"]
    catalog = load_json(CONFIG_DIR / "planted_gaps_catalog.json")
    gap_options = catalog["gap_options"]
    vendors = load_json(PROCESSED_DIR / "vendor_profiles.json")

    output = []
    planted_vendor_ids = []

    for vendor in vendors:
        responses, planted = build_responses(vendor, questions, gap_options)
        if planted:
            planted_vendor_ids.append(vendor["vendor_id"])
        output.append({
            "vendor_id": vendor["vendor_id"],
            "name": vendor["name"],
            "responses": responses,
        })

    out_path = PROCESSED_DIR / "questionnaire_responses.json"
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"Processed {len(output)} vendors -> {out_path}")
    print(f"Planted gaps applied: {len(planted_vendor_ids)}")
    print(f"Vendor IDs with planted gaps: {planted_vendor_ids}")


if __name__ == "__main__":
    main()
