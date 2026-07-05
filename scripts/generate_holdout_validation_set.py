"""
Held-out validation set generator.

Draws a 40-vendor sample disjoint from the original planted-gap set
(vendor_id suffix % 6 != 0) and plants exactly one of 5 independently-written
gaps from config/planted_gaps_catalog_v2_holdout.json into 5 of those
vendors, one gap type each. The remaining 35 sampled vendors get clean
answers only, matching scripts/02_generate_questionnaire_responses.py's
templates.

This exists to measure scripts/03_detect_gaps_and_score.py's real
generalization -- its recall on gaps it was not tuned against -- rather
than its fit to the 83 examples already used to build its detection rules.

Output: data/processed/questionnaire_responses_holdout.json
"""

import json
import random
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONFIG_DIR = ROOT / "config"
PROCESSED_DIR = ROOT / "data" / "processed"

SAMPLE_SIZE = 40
SAMPLE_SEED = 2024  # dedicated to this holdout draw, distinct from Phase 2/3 seeds


def load_json(path):
    with open(path) as f:
        return json.load(f)


def vendor_suffix(vendor_id: str) -> int:
    return int(vendor_id.split("-")[-1])


def applicable_question_ids(vendor, questions):
    frameworks = set(vendor["applicable_frameworks"])
    return [q["id"] for q in questions if frameworks & set(q["control_map"].keys())]


def sla_days(suffix):
    return [10, 14, 21][suffix % 3]


def retention_years(suffix):
    return [3, 5, 7][suffix % 3]


def clean_answer(question_id, vendor, suffix):
    # Same templates as scripts/02_generate_questionnaire_responses.py.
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


def main():
    questions = load_json(CONFIG_DIR / "questionnaire.json")["questions"]
    holdout_catalog = load_json(CONFIG_DIR / "planted_gaps_catalog_v2_holdout.json")
    gap_options = holdout_catalog["gap_options"]
    vendors = load_json(PROCESSED_DIR / "vendor_profiles.json")

    eligible = [v for v in vendors if vendor_suffix(v["vendor_id"]) % 6 != 0]

    rng = random.Random(SAMPLE_SEED)
    sample = rng.sample(eligible, SAMPLE_SIZE)
    sample.sort(key=lambda v: vendor_suffix(v["vendor_id"]))

    gapped_vendor_ids = {
        sample[i]["vendor_id"]: gap_options[i] for i in range(len(gap_options))
    }

    output = []
    for vendor in sample:
        suffix = vendor_suffix(vendor["vendor_id"])
        qids = applicable_question_ids(vendor, questions)
        planted = gapped_vendor_ids.get(vendor["vendor_id"])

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

        output.append({
            "vendor_id": vendor["vendor_id"],
            "name": vendor["name"],
            "responses": responses,
        })

    out_path = PROCESSED_DIR / "questionnaire_responses_holdout.json"
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"Holdout set: {len(output)} vendors -> {out_path}")
    print(f"Planted holdout gaps: {len(gapped_vendor_ids)}")
    for vid, gap in gapped_vendor_ids.items():
        print(f"  {vid}: {gap['question_id']} -- {gap['gap_type']}")


if __name__ == "__main__":
    main()
