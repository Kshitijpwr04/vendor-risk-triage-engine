# Detection Methodology Notes

## Original run: 79.5% recall

The first pass of `scripts/03_detect_gaps_and_score.py` detected 66 of the 83
known planted gaps (79.5% recall), missing 17 -- all concentrated in exactly
two planted gap types:

- **Q2 "encryption in transit gap" (8 misses).** The hedge-phrase list included
  `"relies on network isolation"`, but the planted answer text used the
  conjugation `"currently rely on network isolation"` (subject "calls," not a
  singular vendor). The exact-substring match never fired.
- **Q5 "breach notification timeline exceeds regulatory requirement" (9 misses).**
  The planted answer ("...within 10 business days...") contained none of the
  13 hedge/exception phrases at all -- a timeline stated in business days
  isn't hedging language, it's a number that happens to violate a norm no
  phrase in the list was built to catch.

## Fixes applied

1. Added `"currently rely on network isolation"` to the hedge-phrase list as
   an additional entry (the original phrase was kept, not replaced).
2. Added a separate, numeric/structural detection rule scoped to Q5: a regex
   (`(\d+)\s*business day`) extracts a stated day count, and any value over 3
   (the 72-hour-equivalent threshold) is flagged on its own -- independent of
   the hedge-phrase list.

## Resulting recall: 100%

Re-running after both fixes detected all 83/83 planted gaps, with zero
unexpected false alarms on otherwise-clean answers (the only non-planted
findings remain the 228 SOC2-structural findings from the Q6 `no_report`/
`expired` rule, which are real findings, not noise).

## Limitations

A phrase- and rule-based detector has an inherent ceiling that a semantic
(LLM-based) reader would not have: it only catches gap phrasings its authors
anticipated, so this 100% recall reflects completeness against a known,
enumerated gap catalog rather than a general capability to recognize novel or
differently-worded control gaps.

## Held-out validation

The 100% figure above was measured against the same 83 examples used to build
the detector's rules (the hedge-phrase list and the Q5 business-day regex),
so it doesn't say anything about generalization. To test that separately,
`config/planted_gaps_catalog_v2_holdout.json` adds 5 new gap entries, written
independently (Q3, Q4, Q7, Q1 deliberately avoid every phrase already in the
hedge list; Q9 is a genuinely new gap type -- an unaudited-subcontractor
facility -- that happens to use the word "yet"), planted into a disjoint
40-vendor sample (`vendor_id` suffix `% 6 != 0`, no overlap with the original
83) via `scripts/generate_holdout_validation_set.py`.

Running the existing, unmodified `scripts/03_detect_gaps_and_score.py`
against this holdout set (no rule changes made in response to these results)
detected **1 of 5** holdout gaps -- **20% recall**:

| Vendor | Question | Gap | Detected? |
|---|---|---|---|
| V-0046 | Q3 | No committed vulnerability remediation timeframe | Missed |
| V-0091 | Q4 | Reactive-only log review, no proactive monitoring | Missed |
| V-0112 | Q7 | Disposal driven by storage cost, not a fixed retention schedule | Missed |
| V-0123 | Q9 | Facility managed by unaudited subcontractor | **Detected** (via the pre-existing "not yet" phrase) |
| V-0127 | Q1 | Password reset handled without identity verification | Missed |

Zero unexpected false alarms appeared elsewhere in the holdout set either --
the only other findings were the expected Q6 SOC2-structural ones, unrelated
to the planted gaps.

**100% reflects a detector tuned to known examples; 20% on held-out gaps
reflects its real generalization** -- the gap between those two numbers is
the honest measure of how much this detector actually "understands" versus
how much it has memorized.

## Conclusion

This project deliberately stopped iterating on the rule-based detector
after the held-out validation step, rather than continuing to patch rules
against newly observed misses. Continuing to fix each new miss would
recreate the same overfitting problem being measured -- tuning to a known
set and calling it generalization. The 100% (known-set) vs. 20% (held-out)
split is the intended final result: it demonstrates that phrase/regex-based
detection reliably catches patterns it has seen, but does not generalize
to novel phrasing describing the same underlying control gap. A semantic
(LLM-based) reader would be expected to generalize significantly better,
since it evaluates meaning rather than surface text -- this is left as a
scoped-out future direction for this project rather than implemented, to
keep the pipeline free of API dependencies.
