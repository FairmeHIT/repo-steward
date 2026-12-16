# Repo Steward handoff

## Current progress

Version 0.8.0 covers temporary work, session handoffs, document consolidation reviews, directory depth and post-move reference checks. The CLI stays read-only. Start with [SKILL.md](SKILL.md) for agent behavior and [README.md](README.md) for usage.

## Completed

- Added root handoff placement, an advisory depth limit and document groups to review in `audit --map`.
- Added checks for lost Markdown, HTML and JSON path references after a verified move.
- Ran `python -I -S -B -X utf8 tests/test_steward.py` on Windows and Ubuntu. All 58 tests passed on both.

## Open issues

Document size and numbering can flag useful independent sources and generated outputs. The checks cannot prove semantic equivalence, validate every anchor or resolve dynamic imports. Merges need content review. Existing managed instruction blocks may show drift after the template update.

## Next steps

Review [the audit workflow](references/audit-and-repair.md) against a second documentation project. Compare proposed groups with actual readers, generators and inbound links. Record false positives before tuning thresholds. Keep private fixtures outside the tracked tree.
