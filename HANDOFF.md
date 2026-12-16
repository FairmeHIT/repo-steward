# Repo Steward handoff

## Current progress

Version 1.0.0 is the first stable release. Start with [README.md](README.md) for usage and [SKILL.md](SKILL.md) for agent behavior.

## Completed

- Kept the eight read-only commands. Added bilingual CLI help and shortened the visible setup path in both READMEs.
- Introduced a move plan format check. Older plans can omit titled links. Recreate them before moving files. For completed moves, review original content and callers manually.
- Ran all 78 tests on Windows with Python 3.10 and 3.12 and on Ubuntu under WSL with Python 3.14. See [CONTRIBUTING.md](CONTRIBUTING.md) for commands.
- Earlier local exercises covered 17 placement choices, 69 references across eight layouts and 30 simulated task cycles. The CLI deferred five placement decisions with known answers. Check callers before creating a new directory.

## Open issues

Local tests do not cover macOS. Prior discovery tests found the skill in Codex and Pi. OpenCode also failed to list a control skill, so support there is unconfirmed. Automatic selection and long-term effects have not been established.

## Next steps

Verify the active skill path in a fresh client and compare automatic selection on unfamiliar projects. Keep private fixtures and local reports out of source control.
