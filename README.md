# Repo Steward · 仓库管家

[English](README.en.md) · [使用规则](SKILL.md) · [参与贡献](CONTRIBUTING.md) · [MIT](LICENSE)

让编程 Agent 在写文件前找到合适的位置，在收尾时只检查自己负责的改动。也可以单独运行只读命令行工具，检查存量问题、预览迁移和核对引用。

同一个 `probe.py` 在不同任务里有不同归属。排查超时时用 `.tmp/timeout/probe.py`，团队长期使用时优先复用 `tools/` 或 `scripts/`，回归用例沿用对应包的测试目录。如果根目录的文件已被部署脚本使用，先核实入口，保留原位。

## 快速体验

需要 Python 3.10 或更高版本，仅使用标准库。Git 用于可选的跟踪状态检查。以下命令在克隆后的项目根执行。macOS 和 Linux 可按环境将 `python` 换成 `python3`，Windows 可用 `py -3`。

```sh
git clone https://github.com/FairmeHIT/repo-steward.git
cd repo-steward
python -I -S -B scripts/repo_steward.py --version
python -I -S -B scripts/repo_steward.py place --root . --purpose temp --task timeout --name probe.py
python -I -S -B scripts/repo_steward.py audit --root . --no-git --ref README.md
```

第二条 Python 命令返回候选路径 `.tmp/timeout/probe.py`。它不会创建这个文件或目录。体检默认在终端展示前三类问题，添加 `--json` 可查看完整结果。

## 作为 Agent 技能使用

将仓库克隆到下面两个位置之一，或将已有源码目录链接到该位置。只选一个入口，避免重复发现。安装前先检查源码，并确认目标路径空闲。

| 使用范围 | 放置位置 |
| --- | --- |
| 个人所有项目 | `~/.agents/skills/repo-steward/` |
| 单个项目 | `<项目根>/.agents/skills/repo-steward/` |

例如，在尚未安装的机器上使用用户级入口。以下命令可在 PowerShell 和 Bash 中执行。

```sh
git clone https://github.com/FairmeHIT/repo-steward.git "$HOME/.agents/skills/repo-steward"
```

确认入口下直接包含 `SKILL.md`。在目标项目打开新会话，尝试以下请求。

- `$repo-steward 为评测工具设计最小目录，先不创建。`
- `$repo-steward 给 API 包补超时回归测试，沿用现有测试入口。`
- `$repo-steward 只读体检当前项目，给出优先处理的三类问题。`
- `$repo-steward 预览把 guide.md 移入 docs/，核对 README.md 和回退条件。`

技能支持隐式调用，无法拦截所有写盘。如果客户端未发现，可直接指定 [SKILL.md](SKILL.md) 的绝对路径。参阅 [Codex 技能发现规则](https://developers.openai.com/codex/skills/)。若通过联接或符号链接安装，卸载时只移除核实过的链接，保留源码。

## 直接运行 CLI

每个子命令都需要 `--root`。跨仓时使用脚本绝对路径，`--root` 指向业务项目。文件参数使用相对该目录的路径。所有示例均可加 `--no-git` 跳过 Git 子进程。处理陌生仓库时先阅读 [安全边界](SECURITY.md)。

| 命令 | 使用场景 | 关键参数 |
| --- | --- | --- |
| design | 预览最小结构 | `--type auto` 或指定类型，见[设计指南](references/project-design.md) |
| place | 判断选址及同名冲突 | `--name`、`--purpose`、`--module`、`--task`，见[选址示例](references/file-placement.md) |
| snapshot | 保存写前状态到标准输出 | 重复传 `--path`，加 `--json` |
| check | 只检查任务路径 | `--path`、`--baseline -`、`--ref`，见[生命周期](references/lifecycle.md) |
| audit | 合并存量问题 | `--scope auto`、`project` 或 `workspace` |
| plan | 预览及复核迁移 | 重复传 `--move FROM TO`，复核用 `--verify -` |

### 把写前快照留在内存

以下示例使用 PowerShell 7。在两次调用之间完成实际开发即可，也可以直接运行，观察文件未变化的结果。

```powershell
$cli = 'scripts/repo_steward.py'
$before = python -I -S -B $cli snapshot --root . --path tests/test_io.py --json
$before | python -I -S -B $cli check --root . --path tests/test_io.py --baseline - --json
```

在 Bash 中可使用以下写法。

```bash
cli=scripts/repo_steward.py
before=$(python3 -I -S -B "$cli" snapshot --root . --path tests/test_io.py --json)
printf '%s\n' "$before" | python3 -I -S -B "$cli" check --root . --path tests/test_io.py --baseline - --json
```

显式列出忽略文件、移动两端和实际修改的引用方。漏拍的路径只提示，快照无法判定并发改动的作者。仅传 `--ref` 时，增量检查关注指向本次路径的链接。对本次改动的文档同时传 `--path` 和 `--ref` 可检查出站链接。仅支持简单 Markdown 相对链接，不验证锚点、动态加载和外部调用。

### 体检和迁移预览

存在 `.workspace/` 时自动选择工作空间范围，只检查顶层与可选登记文件 `.workspace/projects.json`。其结构为 `{"projects":[{"path":"app"}]}`。需要深入某个项目时，显式选择该项目根。

```powershell
$cli = 'scripts/repo_steward.py'
$plan = python -I -S -B $cli plan --root . --move README.en.md docs/guide.md --ref README.md --json
$plan | python -I -S -B $cli plan --root . --verify -
```

计划读取源文件计算 SHA-256。复核时检查源、目标和已指定的引用方。即使退出码为 0，也要看每项的 `status` 和 `conflicts`。CLI 不执行移动、删除或提交。人工或 Agent 按授权执行，详见[迁移与回退](references/audit-and-repair.md)。

## 可选规则

在目标根创建 `.repo-steward.json` 才会启用自定义规则。先核实[示例模板](assets/policy-template.json)是否适合项目。最小配置如下。

```json
{
  "version": 1,
  "deny_root": ["*.log"],
  "deny_tracked": [".tmp/", ".env"],
  "protect": ["archive/"],
  "locations": {"test": "tests"}
}
```

- `deny_root` 匹配新增的根文件名。开发前已存在的文件只提示。
- `deny_tracked` 匹配新进入 Git 索引的文件，包括已有未跟踪文件。
- `protect` 添加保护路径，忽略大小写，保留内置保护。
- `locations` 指定相对项目或模块的目录。同名文件有多个候选时返回 `ambiguous`。

除整数 `version` 外均可省略。使用正斜杠，末尾的 `/` 表示固定目录树。无斜杠的模式匹配文件名，其他模式匹配完整相对路径。支持 `*` 通配，可跨目录。禁止规则区分大小写。

| 退出码 | 含义 |
| --- | --- |
| 0 | 命令完成。仍可能有建议、存量问题、跳过项或计划冲突 |
| 1 | check 有基线证据，确认新增明确违规 |
| 2 | 参数、规则或输入无效 |
| 3 | 访问、Git 或指定引用检查不完整 |

普通体检不会因启发式建议失败。CI 使用增量检查时应区分新增违规和执行错误。工具不会自动安装 Git 钩子。可用 `python -I -S -B -X utf8 tests/test_steward.py -v` 运行测试。

[贡献指南](CONTRIBUTING.md) · [安全与隐私](SECURITY.md) · [MIT License](LICENSE)
