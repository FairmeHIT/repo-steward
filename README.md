<div align="center">

# Repo Steward

**A skill and read-only CLI for keeping repositories organized as coding agents work.**

[![Tests](https://github.com/FairmeHIT/repo-steward/actions/workflows/test.yml/badge.svg)](https://github.com/FairmeHIT/repo-steward/actions/workflows/test.yml) [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#start) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[English](README.md) | [简体中文](README.zh-CN.md)

[Task map](#map) · [Quick start](#start) · [Workflows](#workflows) · [Policy](#policy)

</div>

**Repo Steward** helps coding agents follow the conventions of the repository they are working in. Before creating a file, look for an existing home. At the end of the task, review only the paths you touched.

`Agree on a layout → Place files → Check changes → Review and repair`

| Stage | What to do | What carries forward |
| --- | --- | --- |
| **Design** | Agree on directory ownership, entry points, and exceptions. | A short contract in the project's existing instructions |
| **Iteration** | Reuse an existing file or choose a home before writing. Check the task paths afterward. | Explicit placement rules for repeat mistakes |
| **Maintenance** | Audit, preview a small move, update callers, and verify rollback. | A tested fix and a rule to prevent recurrence |

[![Four possible homes for probe.py, depending on its purpose](docs/placement.en.svg)](#placement)

<a id="placement"></a>
## One script, four possible homes

An API request times out. You write `probe.py` to reproduce it. **Who will run it next?**

If you only need it today, keep it in a task directory. If the team will run it again, look for an existing tool or test suite. If deployment already calls the root script, moving it could break the next release. Check the callers first.

<a id="map"></a>
## Task map

| I want to… | Start with | What I get |
| --- | --- | --- |
| 🧭 Lay out a new project | [`design`](#design) | A minimal tree and a reason for each directory |
| 📌 Keep rules across sessions | [`contract`](#contract) | A short instruction block and an optional CI check |
| 📂 Find a home for a new file | [`place`](#place) | A suggested path or existing candidates to review |
| 🔎 Check just my changes | [`snapshot --new` → `check`](#check) | Catch conflicts before writing and review the actual changes afterward |
| 🗂️ Review an unfamiliar repository | [`audit`](#audit) | Up to three priority groups, with evidence and coverage limits |
| 🔀 Move a file safely | [`plan` → `plan --verify`](#plan) | A move preview, possible callers, conflicts, and rollback steps |
| 📚 Consolidate Markdown | [`consolidate`](#consolidate) | Shared text, differences, source locations and draft checks |

<a id="start"></a>
## Quick start

Choose the skill for natural-language requests or run the CLI directly. The checker needs **Python 3.10+** and uses only the standard library. Git adds tracking information. CLI messages are in Chinese. Command flags and JSON field names are in English.

### Use with a coding agent

Ask your agent to read [SKILL.md](SKILL.md) from a trusted checkout. Give it the target repository root, then try this request.

> Use Repo Steward to review this project's entry points and propose a short file placement contract. Reuse existing conventions. Show me the draft before changing files.

For everyday work, try “Add a boundary test for this package. Follow the existing tests and keep temporary output local.” Routine edits can rely on the diff and relevant tests. No full scan or report is required.

For future sessions, merge the approved rules into the instructions your agent already reads. Keep a single authoritative copy. Agents without skill discovery can use the file path or the CLI directly.

<details>
<summary>Optional installation and discovery checks · Codex and Pi</summary>

### Example installation for Codex

For personal use, clone into an unused user skill directory.

```sh
git clone https://github.com/FairmeHIT/repo-steward.git "$HOME/.agents/skills/repo-steward"
```

For a single project, use `.agents/skills/repo-steward/` inside that project instead. You can also link a trusted checkout. Choose one location and check that [SKILL.md](SKILL.md) sits directly inside it.

Open the target project in a new session and try this prompt.

> $repo-steward Review this repository in English. Show the three most important issues, the paths involved, and what you skipped. Leave all files unchanged.

Automatic selection depends on the client. If the skill is missing, give the agent the absolute path to `SKILL.md`. See [Codex skill discovery](https://developers.openai.com/codex/skills/).

### Check discovery in another client

For a single Pi session, point to a trusted checkout with `pi --skill /absolute/path/to/repo-steward/SKILL.md`. Check for `/skill:repo-steward`. Project discovery can depend on trust settings. If multiple copies appear, verify which path is active before editing.

To test automatic selection in a fresh session, ask “Where should this temporary probe go, and what should I leave for the next maintainer?” Check whether the client actually loaded the skill. A sensible answer alone cannot establish that. A typo fix in an existing file should stay lightweight.

</details>

### Try the standalone CLI

```sh
git clone https://github.com/FairmeHIT/repo-steward.git
cd repo-steward
python3 -I -S -B scripts/repo_steward.py place --root . --purpose temp --task timeout --name probe.py
python3 -I -S -B scripts/repo_steward.py audit --root . --no-git --ref README.md --json
```

The first Python command suggests **`.tmp/timeout/probe.py`** without creating it. The second audits this checkout. On Windows, use `py -3` or `python` in place of `python3`.

The workflows below use shorthand. Here is the full command for a short report on another project.

```sh
python3 -I -S -B scripts/repo_steward.py audit --root "../my-project" --no-git
```

To inspect another repository, use the script's absolute path and set `--root` to that repository. File arguments are relative to that root. For unfamiliar projects, start with `--no-git` and review the [security guidance](SECURITY.md) before supplying files.

<a id="workflows"></a>
## Workflows

<a id="design"></a>
### 🧭 Design a project

> $repo-steward Sketch a minimal evaluation project. Separate reusable code from run evidence. Show the layout before creating anything.

Run `design --root . --type eval --contract` to preview a contract. The default `auto` mode uses top-level names as clues. Confirm the actual build, test and release entry points. No files are created. [Project layouts →](references/project-design.md)

<a id="contract"></a>
### 📌 Keep rules across sessions

> Use the project instructions my agent already reads. Keep existing rules, preview any missing file placement guidance and show how to check it in a fresh session.

For a custom agreement, adapt the design draft above. For a standard block you can verify in CI, use `contract`. Choose an instruction file the client actually loads. Here `AGENTS.md` is an example.

```sh
python3 -I -S -B scripts/repo_steward.py contract --root . --entry AGENTS.md
# After reviewing and merging the marked block once
python3 -I -S -B scripts/repo_steward.py contract --root . --entry AGENTS.md --check
```

Copy only the lines from the opening marker through the closing marker. Keep project-specific details outside the block. Skip installation if equivalent rules already exist. Use `--lang zh` on both commands for Chinese. The CLI never writes the file.

The check compares one marked block and a fingerprint of the parsed policy. If the policy or template changes, review the new preview and replace only the approved block. Pin the CLI version in CI. This checks text, so also try a new session without naming the skill. Ask for a one-off probe and its log, then check that both land together away from published results.

<a id="place"></a>
### 📂 Choose a location

> $repo-steward Add a timeout regression test to the API package. Follow the package's existing test layout.

Use `--module packages/api` to scope the search. If `place` returns `ambiguous`, compare `existing` files or `candidates` against the callers and package conventions. A top-level integration suite can coexist with unit tests beside the code.

When `basis` is `fallback`, the CLI found no precedent in a populated project or could not find the requested module. Even a single suggestion like `tests/test_io.py` needs review. Check how the project discovers tests. If the package uses `checks/`, keep the test there and use `snapshot --root . --new packages/api/checks/test_io.py --json` for a baseline. [Placement examples →](references/file-placement.md)

For a routine edit with no path changes, inspect the diff and run relevant tests. For a low-risk addition that follows a clear local convention, check the target is free and confirm the actual paths afterward. Keep the full checks for explicit policy enforcement, moves, shared ownership or sensitive files.

When choosing a single file, `place --root . --purpose test --name test_io.py --snapshot --json` can capture its baseline in the same call. If the candidate is appropriate and the output contains `states`, feed the whole JSON to `check --baseline -` with that exact `--path`. A snapshot does not authorize overwriting a file.

<a id="check"></a>
### 🔎 Check only your changes

Keep short experiments in memory or use standard input. For files needed across steps, `place --root . --purpose temp --task timeout --name probe.py` suggests `.tmp/timeout/probe.py`. Confirm the directory is ignored. The CLI never creates or cleans it.

For a session handoff, use `place --root . --purpose handoff`. Maintain one [HANDOFF.md](HANDOFF.md) with current progress, completed work, open issues and next steps. Reuse an equivalent project entry when one exists. A read-only review can hand off in chat.

**Know where the files belong?** Check them together before writing. Use `--new` for each file you intend to create and `--path` for files whose current state you want to record.

```sh
python3 -I -S -B scripts/repo_steward.py snapshot --root . --new tests/test_io.py --new .tmp/io/probe.py --path README.md --json
```

An occupied or protected target, a path collision, or a violation of `deny_root` or `only_in` stops the batch. Review `conflicts` and retry. Paths in `local_only` match `deny_tracked` and can stay local. A successful snapshot includes `states`. It does not reserve paths or install a hook.

After editing, pass that JSON to `check` and repeat `--path` for each file you actually changed, including ignored outputs and both ends of a move. A snapshot with only `--path` records state without preflight. Without a baseline, checks are advisory.

<details>
<summary>Keep a snapshot in memory · Bash and PowerShell 7</summary>

Run from the Repo Steward checkout. You can run both commands without editing to see an unchanged baseline.

```bash
cli=scripts/repo_steward.py
before=$(python3 -I -S -B "$cli" snapshot --root . --path tests/test_io.py --json)
# Work on tests/test_io.py here.
printf '%s\n' "$before" | python3 -I -S -B "$cli" check --root . --path tests/test_io.py --baseline - --json
```

```powershell
$cli = 'scripts/repo_steward.py'
$before = python -I -S -B $cli snapshot --root . --path tests/test_io.py --json
# Work on tests/test_io.py here.
$before | python -I -S -B $cli check --root . --path tests/test_io.py --baseline - --json
```

</details>

Pass reviewed public documents with `--ref`. To check outgoing links in a changed document, also include it in `--path`. Reference-only documents are checked for links to the selected paths. [Task boundaries →](references/lifecycle.md)

**Before committing**, run `python3 -I -S -B scripts/repo_steward.py check --root . --staged` in a trusted Git checkout. It compares all staged additions against HEAD, including rename destinations, using the current working tree policy. It covers files other agents staged too. It cannot see unstaged or ignored local outputs. No hooks are installed.

<a id="audit"></a>
### 🗂️ Audit a repository

Use `audit --root . --map --json` to review `map.structure`. It lists handoff files, clusters of documents, very short files and deep directories. Check readers, generators and inbound links before consolidating. Keep independent sources and use an index when appropriate.

Aim for three levels below the project root. The optional policy field `"max_depth": 5` sets the advisory threshold from 3 to 5. Data, logs, evaluation records and common output directories are exempt. Proposed paths beyond the threshold produce `depth_advice`.

Use `audit --root .` for a short report or add `--json` for all findings, skipped paths, and errors. A repeated filename is a lead to investigate. Check its role and callers before merging anything.

```sh
python3 -I -S -B scripts/repo_steward.py audit --root . --map --ref README.md --ref SKILL.md --json
```

`map.areas` separates configured locations from directory name hints. `map.links` shows local Markdown links to visible files. `map.identical` groups byte-identical, nonblank texts among the files explicitly supplied with `--ref`. Independent copies can serve different consumers.

In Git mode, duplicate-name and version-copy hints skip untracked files under ignored top-level `.tmp`, `.cache`, `logs`, `dist`, `release`, `build` and `out` directories. Explicit rules still apply.

**Projects inside a larger checkout.** For a trusted parent, use `audit --root work/paper --parent-git work --map --json`. The optional `parent_coverage` section compares just that project's visible files with the enclosing index. Check missing paths and untracked source files before assuming the project can be restored. This does not verify backups.

**Research projects.** Pass reviewed documents individually, for example `audit --root paper --map --ref index.html --ref main.tex --ref intro.tex --ref refs.bib --json`. Inspect `map.entries` for guidance files and `map.separate_entries` for same-name files associated with different manuscript builds. `map.publications` checks static local HTML links, literal LaTeX inputs and common citation keys. Check `skipped` and `incomplete`. A null `unresolved` means bibliography resolution was unavailable. No browser or compiler runs. Findings are advisory.

With `.workspace/` present, automatic scope covers the top level and optional `.workspace/projects.json` registry. The registry accepts `{"projects":[{"path":"app"}]}`. Select an individual project with `--root` for deeper inspection.

<a id="consolidate"></a>
### 📚 Consolidate Markdown

> Compare the two guides. Keep each exception and source. Show conflicting requirements side by side, then propose one reading order. Leave the originals unchanged.

```sh
python3 -I -S -B scripts/repo_steward.py consolidate --root . --source ops.md --source notes.md --ref README.md --json
```

Use your own files. Review `shared`, `unique` and `similar` at the reported lines. Similar wording can hide a changed threshold or a reversed instruction. Check which rule applies and why.

Add `--draft merged.md` to compare a separate draft with the originals. The CLI compares nonblank lines, fenced code blocks, nearest headings and simple inline link targets. It flags missing text, changed context and lost links. A paraphrase can require review. Inspect `added` for unsupported claims even when the check passes. Keep the originals until you verify the meaning, anchors and callers. The command never writes or deletes files.

<a id="plan"></a>
### 🔀 Preview a move

**Upgrading from 0.9.x?** Regenerate and verify move plans before moving files. If a move already happened, compare the originals and saved caller list manually.

List source and destination with `--move`. Repeat `--ref` for known callers. Review each row's `status` and `conflicts`, even when the command succeeds.

<details>
<summary>Preview a documentation move and verify the plan · PowerShell 7</summary>

```powershell
$cli = 'scripts/repo_steward.py'
$plan = python -I -S -B $cli plan --root . --move README.zh-CN.md docs/guide.md --ref README.md --ref README.zh-CN.md --json
$verified = $plan | python -I -S -B $cli plan --root . --verify - --json
$verified | ConvertFrom-Json | Select-Object -ExpandProperty moves
```

The preview hashes the source with SHA-256. Verification checks for changes to the source, destination, and supplied references. The example leaves both README files in place.

If every move passes verification, the verified JSON includes `states` for both ends and the reviewed references. Keep this pre-move result for `check --baseline -` and list only the files you actually changed. A plain preview or a failed verification cannot serve as a baseline.

After an authorized move with unchanged file contents, run `$verified | python -I -S -B $cli plan --root . --after - --json`. It checks that each source is gone, destination bytes match and reviewed links still resolve. Include a moving Markdown file in the original `--ref` list to detect links that silently point to a different file. Review changed callers and possible references to old names separately.

</details>

Include reviewed callers in the original `--ref` list. `plan --after` compares expected targets and counts for single-line inline Markdown links and images, static HTML links and exact project-relative path values in JSON. This includes links such as `[guide](<user guide.md> "Start here")`. Review `missing_references` even when a replacement link opens successfully. Verify reference-style links, anchors, dynamic consumers and merged content separately.

The CLI never moves, deletes, stages, or commits files. An authorized person or agent performs the move and updates references. Simple Markdown link checks cannot verify anchors, dynamic imports, or external consumers. [Verification and rollback →](references/audit-and-repair.md)

<a id="policy"></a>
## Policy and exit codes

To enable project rules, adapt the [policy template](assets/policy-template.json) as `.repo-steward.json` in the target root. Only `"version": 1` is required. Review rule changes separately. They invalidate existing snapshots and plans. Capture a new baseline before the next edit.

<details>
<summary>Example policy and pattern matching</summary>

```json
{
  "version": 1,
  "deny_root": ["*.log"],
  "only_in": {"test_*.py": ["tests/", "packages/api/test/"]},
  "deny_tracked": [".tmp/", ".env"],
  "protect": ["archive/"],
  "locations": {"test": "tests"}
}
```

| Field | Purpose |
| --- | --- |
| `deny_root` | Flag new files matching a root filename pattern |
| `only_in` | Map filename patterns to permitted project-relative directory trees. All matching patterns apply. This checks placement. Use `locations` for suggestions. |
| `deny_tracked` | Flag files newly added to the Git index |
| `protect` | Extend built-in path protections |
| `locations` | Suggest a directory for each role relative to its project or module |

Use forward slashes. A trailing slash denotes a fixed subtree. Other patterns match a basename or, when they contain a slash, a full relative path. The wildcard `*` can span directories. Protection ignores case. Deny patterns are case-sensitive.

</details>

| Exit | Meaning |
| --- | --- |
| `0` | Completed. Review suggestions, skipped paths, and plan conflicts. |
| `1` | A preflight conflict, a new explicit violation, a failed `plan --after`, a draft requiring review under `consolidate --draft`, invalid contract markers, or a missing or outdated block under `contract --check`. |
| `2` | Invalid arguments, policy, or input. |
| `3` | Incomplete inspection. Review the reported errors. |

## Contribute

[Contributing](CONTRIBUTING.md) · [Security and privacy](SECURITY.md) · [MIT License](LICENSE)

Run `python3 -I -S -B -X utf8 tests/test_steward.py -v` to test the CLI. Issues and pull requests are welcome in English or Chinese.
