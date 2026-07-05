# Raw data — confirmed real dataset schemas

1. **companies.csv** — from a Kaggle SaaS/company directory dataset.
   Real columns: Name, URL, Type, Category, Keywords, Description
   Note: dataset skews toward large, well-known companies (LinkedIn,
   Google, GitHub, etc.) — fine for demo purposes, but worth noting in
   your writeup that a real vendor portfolio would skew smaller/less-known.
   Also contains at least one known data quality issue (a "Google" row
   with a mismatched law-firm description) — the script auto-flags rows
   like this into data/processed/data_quality_flags.json.

2. **hipaa_breaches.csv** — real HHS OCR breach portal export.
   Real columns: index, Name of Covered Entity, State, Covered Entity Type,
   Individuals Affected, Breach Submission Date, Type of Breach,
   Location of Breached Information, Business Associate Present, Web Description

3. **gdpr_violations.csv** — real GDPR Enforcement data
   (kaggle.com/datasets/jessemostipak/gdpr-violations).
   Real columns: id, picture, name (enforcing country), price (fine, EUR),
   authority, date, controller, article_violated, type, source

All three schemas are confirmed and the script
(scripts/01_build_vendor_profiles.py) is written against these exact
column names. These CSVs are gitignored — see .gitignore.
