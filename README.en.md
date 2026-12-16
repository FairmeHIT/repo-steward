# Repo Steward

[简体中文](README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT](LICENSE)

Repo Steward helps coding agents decide where a new file belongs, check the paths they changed, and review a move before touching the working tree. The standalone Python CLI is read-only. Its messages are in Chinese. JSON field names and command flags are in English.

A one-off probe might go in `.tmp/timeout/`. A reusable diagnostic belongs with existing tools. A regression test should follow the owning package's test layout. If deployment depends on a root script, keep it in place and verify the callers first.

## Try the CLI

Use Python 3.10+ with the standard library. Git is optional. On Windows, substitute `py -3` for `python3`.

```sh
git clone https://github.com/FairmeHIT/repo-steward.git
cd repo-steward
python3 -I -S -B scripts/repo_steward.py place --root . --purpose temp --task timeout --name probe.py
python3 -I -S -B scripts/repo_steward.py audit --root . --no-git --ref README.md --json
```

The first Python command suggests `.tmp/timeout/probe.py`. No directories are created. Use an absolute path to the script and set `--root` to another project to inspect it. File arguments are relative to that root. Use `--no-git` for untrusted repositories and review the [limits](SECURITY.md) before supplying file contents.

## Install as a Codex skill

Choose one location. Clone to `$HOME/.agents/skills/repo-steward` for personal use or to `.agents/skills/repo-steward` inside a project. You can also link a trusted checkout into one of these directories. The destination must be unused. The [skill entry point](SKILL.md) belongs directly inside the destination.

```sh
git clone https://github.com/FairmeHIT/repo-steward.git "$HOME/.agents/skills/repo-steward"
```

Try “$repo-steward review this repository in English and show me the top three issues without changing files.” Implicit selection depends on the client. You can also provide the path to SKILL.md explicitly.

## Check only your changes

```bash
cli=scripts/repo_steward.py
before=$(python3 -I -S -B "$cli" snapshot --root . --path tests/test_io.py --json)
# Work on the selected files here.
printf '%s\n' "$before" | python3 -I -S -B "$cli" check --root . --path tests/test_io.py --baseline - --json
```

Repeat `--path` for every file, including ignored files and both ends of moves. The tool cannot identify authors or infer writes outside the list. Omit the baseline to get advisory results. For a public Markdown document, pass both `--path` and `--ref` to check its outgoing links. Reference-only documents are checked for links to the selected paths.

Use `design --root . --type eval` for a suggested layout. Use `audit --root . --scope workspace` to inspect just the top level and optional project registry. Use `plan --root . --move old.md docs/new.md --ref README.md --json` to preview a move. Send that JSON to `plan --root . --verify -` on standard input before acting. Review conflicts, hashes, callers and rollback conditions. The CLI never executes the move.

## Policy and exit codes

To opt in, adapt the [example](assets/policy-template.json) as `.repo-steward.json` at the target root. Only `"version": 1` is required. Use `deny_root` for new root filenames, `deny_tracked` for newly indexed paths, `protect` to add exclusions, and `locations` to suggest directories per role. A trailing slash identifies a fixed subtree. Other patterns match a basename or a root-relative path if they contain a slash. The wildcard `*` can span directories. Protection is case-insensitive. Deny patterns are case-sensitive.

| Exit | Meaning |
| --- | --- |
| 0 | Completed. Review suggestions, skipped paths and plan conflicts. |
| 1 | A baseline confirms a new explicit violation in check. |
| 2 | Invalid arguments, policy or input. |
| 3 | Incomplete inspection. Review errors. |

Run `python3 -I -S -B -X utf8 tests/test_steward.py -v` to test the CLI.
