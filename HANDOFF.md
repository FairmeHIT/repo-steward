# Repo Steward handoff

## Current progress

Version 0.9.0 adds read-only Markdown comparison and draft verification. Start with [SKILL.md](SKILL.md) for agent behavior and [README.md](README.md) for usage.

## Completed

- Added `consolidate` to compare source locations, flag changed numbers in similar statements and check draft links and heading context.
- Reviewed two existing indexes and tested a synthetic consolidation with conflicting thresholds. The conflict remained visible for review.
- Ran `python -I -S -B -X utf8 tests/test_steward.py` on Windows and Ubuntu. All 64 tests passed on both.

## Open issues

Rewording or regrouping a document can trigger a review even if no facts are lost. Conversely, a textual match cannot verify which version applies. Review added claims, qualifications, tables, anchors and incoming links before replacing a source.

## Next steps

Exercise [the audit workflow](references/audit-and-repair.md) against independent documentation projects. Measure missed conflicts and review effort for paraphrases and multilingual documents before tuning similarity thresholds. Keep private fixtures outside the tracked tree.
