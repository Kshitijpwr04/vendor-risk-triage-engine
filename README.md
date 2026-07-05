# Vendor Risk Triage Engine

An automation pipeline that takes raw vendor data, generates and scores
security questionnaire responses using AI, tiers vendors by risk across
multiple compliance frameworks, and auto-generates severity-ranked tickets
for the vendors that need human review.

## What's actually automated (and what isn't)
Automated: inherent risk tiering, questionnaire response generation (synthetic,
for demo purposes), control-gap detection, auto-clearance of low-risk vendors,
ticket/finding generation with deterministic severity, reassessment staleness
flagging, batch reporting.

Not automated, by design: the actual risk treatment decision (fix / accept /
compensating control), evidence sufficiency verification, ticket closure,
and reassessment prioritization. AI drafts a suggested remediation; a human
(me) reviews, decides, and closes. This mirrors how real TPRM programs are
starting to use AI — as a drafting assistant, not an autonomous approver.

## Multi-framework design
- `config/frameworks/` — control catalogs for HIPAA, NIST, PCI-DSS, GDPR
- `config/questionnaire.json` — one shared question bank, each question
  tagged to the specific control it maps to in every applicable framework,
  plus a fixed severity weight
- `config/framework_applicability_rules.json` — which frameworks apply to
  a given vendor (NIST is baseline; HIPAA/PCI-DSS/GDPR apply conditionally)
- `config/severity_rules.json` — deterministic severity assignment;
  AI identifies the gap, this config (not AI) determines resulting severity

Starting framework: **HIPAA**. NIST, PCI-DSS, and GDPR are wired in from
day one so adding assessment depth for any of them later needs no
pipeline rewrite.

## Data sources
- Vendor identity: Kaggle SaaS Companies Dataset (or similar) + Mockaroo-
  generated synthetic attributes (SOC2 status, service type, applicability flags)
- Real-world risk signal: HHS OCR breach portal (HIPAA) and the GDPR
  Enforcement Tracker (GDPR) — cross-referenced by vendor name; a match
  escalates severity. PCI-DSS and NIST have no equivalent public
  enforcement database, so their signal relies more heavily on the
  questionnaire + AI layer.
- Questionnaire responses: AI-generated per vendor profile, with a known
  subset of deliberately planted control gaps for measuring detection accuracy

## Ticket lifecycle
open → evidence_requested → evidence_received → under_review →
remediation_plan_agreed → remediation_in_progress → verified_closed
(or → risk_accepted, with documented justification)

## Structure
- `config/` — framework catalogs, questionnaire, applicability + severity rules
- `data/raw/` — source datasets (not committed if large — see .gitignore)
- `data/processed/` — cleaned, unified vendor profiles
- `scripts/` — pipeline: profile assignment, AI questionnaire fill,
  AI control mapping, scoring, ticket generation
- `batches/` — one JSON output per weekly batch run
- `tickets/` — ticket schema + individual ticket records, tracked to closure
- `dashboard/` — static site reading batch JSONs; most recent batch on
  landing, sidebar of all past batches

## Status
Phase 1: scaffold + multi-framework config + severity rules — done
Phase 2: vendor data prep (Kaggle + Mockaroo + real signal matching) — next
