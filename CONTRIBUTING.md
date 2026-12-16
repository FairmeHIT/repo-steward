# Contributing · 参与贡献

Issues and pull requests in English or Chinese are welcome. Include a minimal synthetic example, expected behavior, the actual result, OS, Python version and Git version where relevant. Please read [SECURITY.md](SECURITY.md) before sharing logs.

## Local checks

Use Python 3.10+ and Git. No package installation is needed. From the repository root, run the following commands with your chosen Python interpreter.

```sh
python -I -S -B -X utf8 tests/test_steward.py -v
python -I -S -B scripts/repo_steward.py audit --root . --no-git --ref SKILL.md --ref README.md --json
git diff --check
```

Tests create disposable fixtures under `.tmp/`. Git-specific tests require Git. Include a regression test for bug fixes. For CLI changes, update the Chinese and English examples and check exit codes, JSON and read-only behavior. Keep the runtime standard-library only.

## Cross-project review

Run `python -I -S -B -X utf8 tests/test_steward.py -k generalization -v` to exercise layout decisions across disposable fixtures. Include both positive and counterexamples when changing heuristics. For example, adding a second plausible source directory should prompt a review unless a local rule or an existing file resolves the choice.

For a release review, agree on expected outcomes before running the candidate. Keep projects used during development separate from those used for evaluation. Compare the same tasks against the previous release. Count ambiguous decisions, missed conflicts, unrelated writes and unnecessary CLI calls. Report project counts, assumptions and limits. Keep private data local.

Preserve the distinction between heuristics and explicit policy. Include cases with pre-existing user changes and excluded paths. A skipped file must remain visible as an inspection limit. Never depend on a contributor's repository layout, account or machine-specific configuration.

欢迎使用中文或英文提交问题和补丁。请附最小复现、系统和解释器版本，使用合成数据。涉及规则时，说明如何避免将存量问题误判为新增违规。提交前运行以上命令。
