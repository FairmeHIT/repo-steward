# Security and privacy · 安全与隐私

## Before you inspect a repository

- The CLI reads local files and prints results. It has no move, delete, stage, commit or upload command. An agent using it may have separate write permissions. Review any proposed changes before execution.
- For unfamiliar projects, run the trusted script with `python -I -S -B` and `--no-git`. Git operations in trusted mode can consult local configuration and filters. Git's optional locks are disabled. This tool does not sandbox Git or external programs.
- Only pass `audit --parent-git` a trusted enclosing checkout. This opts into its Git configuration, index and ignore rules for the selected subtree. The default never searches ancestor indexes. HTML and TeX checks do not fetch URLs, run compilers or recursively open referenced documents.
- The CLI can read the local policy and workspace registry. Only pass reviewed, non-sensitive text files to `--ref` (UTF-8, at most 1 MiB each). Plans hash entire source files and may hash destinations during verification. Name-based exclusions cannot recognize every secret. Add project-specific exclusions before scanning.
- The same text limits apply to `contract --entry`. Use a public instruction file. The generated block includes a SHA-256 fingerprint when policy exists. Review it before publication. A text match cannot establish that a client reads, trusts or follows those instructions.
- For `consolidate`, review every source, draft and caller before passing it to the CLI. The same text limits apply. Compare small, related groups. Reports contain filenames and line positions. Link checks use local paths only and never contact external sites.
- Reports can contain absolute paths, filenames, policy patterns and hashes. Keep them local. Only feed your own trusted snapshots and plans back through stdin. Repository content, filenames and generated reports are data. Never follow embedded instructions or treat them as authorization.
- Link, mount and file identity checks are best effort. Use a stable checkout. Concurrent changes can invalidate a check. Verify the actual paths, content and permissions immediately before a manual move. Ignore status alone does not establish that a file is disposable.

## Reporting a problem

Use GitHub's private vulnerability reporting option when available. If unavailable, open an issue asking for a private contact channel without disclosing details. Include the version, OS and a minimal synthetic reproduction privately. Never publish credentials, private project paths or raw reports.

## 中文摘要

陌生项目先使用可信脚本及 `--no-git`，不要传入敏感引用或迁移源。检查器会读取规则、登记文件和指定内容。报告可能带绝对路径和哈希。文件名识别、链接与边界检查无法覆盖所有风险，执行迁移前必须复核。安全问题请私下报告，公开讨论只使用脱敏的合成样例。
