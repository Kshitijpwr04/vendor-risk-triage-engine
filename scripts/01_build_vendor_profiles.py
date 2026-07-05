"""
Phase 2: Build unified vendor profiles.

Loads raw vendor identity data (Kaggle) and cross-references it against
real regulatory signal (HHS OCR HIPAA breaches, GDPR Enforcement Tracker
fines) to flag vendors with documented history. Assigns the remaining
profile fields (SOC2 status, last assessment date, framework applicability
flags) using explicit, documented rules -- not randomly for fields that
matter to scoring, and clearly-labeled synthetic randomness only where
real-world equivalents genuinely don't exist for a portfolio project.

Output: data/processed/vendor_profiles.json
"""

import json
import random
import difflib
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"
PROCESSED_DIR = Path(__file__).parent.parent / "data" / "processed"
CONFIG_DIR = Path(__file__).parent.parent / "config"

random.seed(42)  # reproducible synthetic assignment across runs

# ---- Keyword rules for service_type / sensitivity inference ----
HEALTHCARE_KEYWORDS = ["health", "care", "clinic", "medical", "diagnostic", "wellness"]
FINANCIAL_KEYWORDS = ["financial", "pay", "bank", "capital", "invest"]
RETAIL_KEYWORDS = ["retail", "shop", "commerce", "store"]
EU_DOMAIN_SUFFIXES = [".eu", ".de", ".fr", ".ie", ".nl", ".es", ".it"]

FUZZY_MATCH_THRESHOLD = 0.82  # difflib similarity ratio cutoff for name matching


def fuzzy_match_name(name, candidate_list, threshold=FUZZY_MATCH_THRESHOLD):
    """Return the best matching candidate name if similarity clears threshold, else None."""
    name_norm = name.strip().lower()
    best_match, best_score = None, 0.0
    for candidate in candidate_list:
        score = difflib.SequenceMatcher(None, name_norm, candidate.strip().lower()).ratio()
        if score > best_score:
            best_match, best_score = candidate, score
    if best_score >= threshold:
        return best_match, best_score
    return None, best_score


def infer_service_type(profile_text: str) -> str:
    text_l = (profile_text or "").lower()
    if any(k in text_l for k in HEALTHCARE_KEYWORDS):
        return "healthcare_saas"
    if any(k in text_l for k in FINANCIAL_KEYWORDS + RETAIL_KEYWORDS):
        return "payment_processing"
    if any(k in text_l for k in ["cloud", "hosting", "infrastructure", "server"]):
        return "infrastructure"
    return "application"


def infer_handles_phi(profile_text: str, hipaa_match) -> bool:
    if hipaa_match is not None:
        return True
    text_l = (profile_text or "").lower()
    return any(k in text_l for k in HEALTHCARE_KEYWORDS)


def infer_handles_payment_data(profile_text: str) -> bool:
    text_l = (profile_text or "").lower()
    return any(k in text_l for k in FINANCIAL_KEYWORDS + RETAIL_KEYWORDS) or "e-commerce" in text_l


def extract_domain(url: str) -> str:
    if not url or pd.isna(url):
        return ""
    domain = str(url).replace("https://", "").replace("http://", "").replace("www.", "")
    return domain.split("/")[0]


def synthetic_employee_count() -> int:
    # No employee count field exists in this dataset -- clearly-labeled
    # synthetic assignment, weighted toward small/mid-size since that's
    # the realistic bulk of a real vendor portfolio.
    return random.choices(
        [random.randint(10, 100), random.randint(101, 500), random.randint(501, 5000)],
        weights=[0.5, 0.3, 0.2],
        k=1,
    )[0]


def infer_handles_eu_personal_data(domain: str, gdpr_match) -> bool:
    if gdpr_match is not None:
        return True
    domain_l = (domain or "").lower()
    return any(domain_l.endswith(suffix) for suffix in EU_DOMAIN_SUFFIXES)


def infer_data_sensitivity(handles_phi, handles_payment_data, handles_eu_personal_data) -> str:
    flags_true = sum([handles_phi, handles_payment_data, handles_eu_personal_data])
    if flags_true >= 2:
        return "high"
    if flags_true == 1:
        return "medium"
    return "low"


def synthetic_soc2_status() -> str:
    # Weighted synthetic assignment -- no public dataset of vendor SOC2 status exists.
    return random.choices(
        ["has_report", "expired", "no_report"],
        weights=[0.55, 0.20, 0.25],
        k=1,
    )[0]


def synthetic_last_assessment_date() -> str:
    days_ago = random.randint(0, 730)  # up to 24 months ago
    date = datetime(2026, 7, 5) - timedelta(days=days_ago)
    return date.strftime("%Y-%m-%d")


def determine_applicable_frameworks(handles_phi, handles_payment_data, handles_eu_personal_data):
    frameworks = ["NIST"]  # baseline, always applies
    if handles_phi:
        frameworks.append("HIPAA")
    if handles_payment_data:
        frameworks.append("PCI-DSS")
    if handles_eu_personal_data:
        frameworks.append("GDPR")
    return frameworks


def build_profiles(sample_size=None):
    # companies.csv has a stray trailing ", " after Description on every data
    # row (7 fields vs. 6 header names). Left unhandled, pandas' C parser
    # treats the first column as an implicit index and silently shifts every
    # column one to the right. usecols pins parsing to the 6 named columns
    # by position and drops the phantom trailing field.
    companies = pd.read_csv(RAW_DIR / "companies.csv", index_col=False, usecols=range(6))
    hipaa_breaches = pd.read_csv(RAW_DIR / "hipaa_breaches.csv")
    gdpr_violations = pd.read_csv(RAW_DIR / "gdpr_violations.csv")

    if sample_size:
        companies = companies.sample(n=min(sample_size, len(companies)), random_state=42)

    # Real HHS OCR breach portal column names
    hipaa_entity_names = hipaa_breaches["Name of Covered Entity"].dropna().tolist()
    gdpr_controller_names = gdpr_violations["controller"].dropna().tolist()

    profiles = []
    data_quality_flags = []

    for i, row in companies.reset_index(drop=True).iterrows():
        name = row["Name"]
        category = row.get("Category", "")
        keywords = row.get("Keywords", "")
        description = row.get("Description", "")
        url = row.get("URL", "")
        domain = extract_domain(url)

        # Combined text blob drives keyword-based inference since there's
        # no clean single "industry" column in this dataset.
        profile_text = f"{category} {keywords} {description}"

        # Basic data quality check: if the company name doesn't appear
        # anywhere in its own description, flag it for manual review
        # rather than silently trusting a possibly-mismatched row.
        if name and description and name.strip().lower() not in str(description).lower():
            data_quality_flags.append({
                "row_name": name,
                "issue": "Name does not appear in Description -- possible data mismatch, review before using",
                "description_snippet": str(description)[:120],
            })

        hipaa_match_name, hipaa_score = fuzzy_match_name(name, hipaa_entity_names)
        gdpr_match_name, gdpr_score = fuzzy_match_name(name, gdpr_controller_names)

        hipaa_detail = None
        if hipaa_match_name:
            match_row = hipaa_breaches[hipaa_breaches["Name of Covered Entity"] == hipaa_match_name].iloc[0]
            hipaa_detail = {
                "matched_entity": hipaa_match_name,
                "match_confidence": round(hipaa_score, 2),
                "entity_type": match_row.get("Covered Entity Type"),
                "breach_type": match_row.get("Type of Breach"),
                "location_of_breached_info": match_row.get("Location of Breached Information"),
                "business_associate_present": bool(match_row.get("Business Associate Present", False)),
                "individuals_affected": int(match_row.get("Individuals Affected", 0)) if pd.notna(match_row.get("Individuals Affected")) else None,
                "breach_submission_date": str(match_row.get("Breach Submission Date")),
            }

        gdpr_detail = None
        if gdpr_match_name:
            match_row = gdpr_violations[gdpr_violations["controller"] == gdpr_match_name].iloc[0]
            gdpr_detail = {
                "matched_controller": gdpr_match_name,
                "match_confidence": round(gdpr_score, 2),
                "article_violated": match_row.get("article_violated"),
                "fine_amount_eur": float(match_row.get("price", 0)) if pd.notna(match_row.get("price")) else None,
                "violation_type": match_row.get("type"),
                "enforcing_country": match_row.get("name"),
            }

        handles_phi = infer_handles_phi(profile_text, hipaa_detail)
        if hipaa_detail and hipaa_detail.get("business_associate_present"):
            handles_phi = True
        handles_payment_data = infer_handles_payment_data(profile_text)
        handles_eu_personal_data = infer_handles_eu_personal_data(domain, gdpr_detail)

        profile = {
            "vendor_id": f"V-{i+1:04d}",
            "name": name,
            "category": category,
            "employee_count": synthetic_employee_count(),
            "domain": domain,
            "service_type": infer_service_type(profile_text),
            "data_sensitivity": infer_data_sensitivity(handles_phi, handles_payment_data, handles_eu_personal_data),
            "handles_phi": handles_phi,
            "handles_payment_data": handles_payment_data,
            "handles_eu_personal_data": handles_eu_personal_data,
            "applicable_frameworks": determine_applicable_frameworks(
                handles_phi, handles_payment_data, handles_eu_personal_data
            ),
            "soc2_status": synthetic_soc2_status(),
            "last_assessment_date": synthetic_last_assessment_date(),
            "real_world_signal": {
                "hipaa_breach_match": hipaa_detail,
                "gdpr_fine_match": gdpr_detail,
            },
        }
        profiles.append(profile)

    return profiles, data_quality_flags


if __name__ == "__main__":
    profiles, data_quality_flags = build_profiles()
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    out_path = PROCESSED_DIR / "vendor_profiles.json"
    with open(out_path, "w") as f:
        json.dump(profiles, f, indent=2)

    dq_path = PROCESSED_DIR / "data_quality_flags.json"
    with open(dq_path, "w") as f:
        json.dump(data_quality_flags, f, indent=2)

    matched_hipaa = sum(1 for p in profiles if p["real_world_signal"]["hipaa_breach_match"])
    matched_gdpr = sum(1 for p in profiles if p["real_world_signal"]["gdpr_fine_match"])
    print(f"Built {len(profiles)} vendor profiles -> {out_path}")
    print(f"  HIPAA breach matches: {matched_hipaa}")
    print(f"  GDPR fine matches: {matched_gdpr}")
    print(f"  handles_phi: {sum(p['handles_phi'] for p in profiles)}")
    print(f"  handles_payment_data: {sum(p['handles_payment_data'] for p in profiles)}")
    print(f"  handles_eu_personal_data: {sum(p['handles_eu_personal_data'] for p in profiles)}")
    print(f"  Data quality flags raised: {len(data_quality_flags)} -> {dq_path}")
