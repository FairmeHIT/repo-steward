<div align="center">

# Repo Steward · 仓库管家

**一个帮助编程智能体持续维护仓库秩序的通用技能，配有只读命令行工具。**

[![Tests](https://github.com/FairmeHIT/repo-steward/actions/workflows/test.yml/badge.svg)](https://github.com/FairmeHIT/repo-steward/actions/workflows/test.yml) [![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#start) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[English](README.md) | [简体中文](README.zh-CN.md)

[任务地图](#map) · [快速开始](#start) · [常用流程](#workflows) · [项目规则](#policy)

</div>

**Repo Steward** 帮助编程 Agent 沿用项目已有的目录约定。新建文件前，先找能复用的维护入口。任务收尾时，只检查本次负责的路径。

`约定目录职责 → 选择文件位置 → 检查本次改动 → 体检与修复`

| 阶段 | 关键动作 | 为下一次任务留下什么 |
| --- | --- | --- |
| **设计初期** | 确定目录职责、固定入口和例外 | 写入项目现有指令的短契约 |
| **日常迭代** | 写前判断能否复用，收尾只检查任务路径 | 对反复出现的错放问题制定明确规则 |
| **存量治理** | 体检、分批预览、同步引用、验证和回退 | 经验证的修复和防止复发的约定 |

[![同一个 probe.py 按用途选择四种去向](docs/placement.zh-CN.svg)](#placement)

<a id="placement"></a>
## 同一个脚本，四种去向

一次 API 请求超时，你写了 `probe.py` 来复现问题。**下次谁还会运行它？**

只用一次，就放进任务专属临时目录。团队会反复用，先查已有工具和测试。如果部署脚本已经调用根目录的 `probe.py`，搬动它可能影响下次发布，先保留原位并核实调用方。

<a id="map"></a>
## 任务地图

| 我想做什么 | 从哪里开始 | 会得到什么 |
| --- | --- | --- |
| 🧭 设计新项目 | [`design`](#design) | 最小目录树和每个目录的用途 |
| 📌 跨会话沿用约定 | [`contract`](#contract) | 可合并到项目指令的短约定和可选的 CI 检查 |
| 📂 给新文件选址 | [`place`](#place) | 建议路径或待核实的同名文件 |
| 🔎 只检查本次改动 | [`snapshot --new` → `check`](#check) | 写前发现路径冲突，收尾核对实际改动 |
| 🗂️ 了解陌生仓库 | [`audit`](#audit) | 最优先的三类问题、判断依据和未覆盖范围 |
| 🔀 搬迁文件 | [`plan` → `plan --verify`](#plan) | 迁移预览、潜在引用方、冲突和回退方法 |
| 📚 整合 Markdown | [`consolidate`](#consolidate) | 相同与差异内容、原文位置及草稿复核 |

<a id="start"></a>
## 快速开始

想用自然语言交代任务，可以安装技能。想直接查看结果，可以单独运行 CLI。检查器仅需 **Python 3.10+** 标准库，Git 可补充跟踪状态。命令行提示使用中文，参数名和 JSON 字段名使用英文。

### 配合编程智能体使用

提供可信源码中的 [SKILL.md](SKILL.md) 路径和目标项目根，试试这条请求。

> 使用 Repo Steward，核对现有入口和同类目录，起草一份简短的文件管理契约。沿用项目惯例，先预览，不改文件。

日常开发可以直接说“给这个包补一个边界测试，沿用已有测试习惯，临时输出留在本地”。普通原位小改看差异和相关测试即可，无需全仓扫描或例行写报告。

希望下次任务继续遵守时，把认可的规则合并到智能体原本就会读取的项目指令里，同一条规则只维护一处。不支持自动发现技能的客户端也可以显式读取技能文件或直接运行 CLI。

<details>
<summary>可选安装与客户端发现检查 · Codex 和 Pi</summary>

### 接入示例 · Codex

个人使用时，确认目标目录空闲后运行以下命令。

```sh
git clone https://github.com/FairmeHIT/repo-steward.git "$HOME/.agents/skills/repo-steward"
```

若只服务一个项目，可改为克隆到该项目的 `.agents/skills/repo-steward/`。也可链接已有的可信源码目录。选择一个入口，确认目录下直接包含 [SKILL.md](SKILL.md)。

在目标项目打开新会话，试试这条指令。

> $repo-steward 只读体检当前仓库，按优先级列出三类问题、涉及的路径和跳过的范围。不要改文件。

是否自动调用取决于客户端。如果没有发现技能，可直接提供 `SKILL.md` 的绝对路径。参阅 [Codex 技能发现规则](https://developers.openai.com/codex/skills/)。

### 在其他客户端核实技能发现

Pi 单次会话可以用 `pi --skill /absolute/path/to/repo-steward/SKILL.md` 指向已核实的技能，再查看是否出现 `/skill:repo-steward`。项目级发现可能受信任设置影响。如果列出了同名副本，先确认当前使用的路径。

验证自动调用时，在新会话里直接问“这个临时探针应该放哪里，接手人需要哪些信息？”。查看客户端是否实际加载了技能。仅凭回答合理无法确认调用。原位改错别字这类任务应保持轻量。

</details>

### 单独运行 CLI

```sh
git clone https://github.com/FairmeHIT/repo-steward.git
cd repo-steward
python3 -I -S -B scripts/repo_steward.py place --root . --purpose temp --task timeout --name probe.py
python3 -I -S -B scripts/repo_steward.py audit --root . --no-git --ref README.md --json
```

第一条 Python 命令会建议使用 **`.tmp/timeout/probe.py`**，不会创建文件。第二条命令体检刚克隆的仓库。Windows 用户可以把 `python3` 换成 `py -3` 或 `python`。

下文的命令简写省略了脚本路径。把 `audit --root .` 展开后可直接运行。

```sh
python3 -I -S -B scripts/repo_steward.py audit --root "../my-project" --no-git
```

检查其他仓库时，使用脚本绝对路径，`--root` 指向目标仓库，文件参数相对该目录填写。陌生仓库先加 `--no-git`，指定读取哪些文件前先了解[安全边界](SECURITY.md)。

<a id="workflows"></a>
## 常用流程

<a id="design"></a>
### 🧭 设计项目

> $repo-steward 给评测工具设计最小目录，把可复用代码和每次运行的证据分开。先预览，暂不创建。

运行 `design --root . --type eval --contract` 预览评测项目契约。默认的 `auto` 模式按顶层名称推断项目类型，实际构建、测试和发布入口仍需核实。预览不会创建文件。[目录设计指南 →](references/project-design.md)

<a id="contract"></a>
### 📌 跨会话沿用约定

> 找到当前智能体实际读取的项目指令。保留已有规则，预览需要补充的文件归属约定，并说明如何在新会话中验证。

需要自定义条款时，可以改写上面的设计草案。需要在 CI 中核对标准约定时，使用 `contract`。示例中的 `AGENTS.md` 可以换成客户端实际读取的入口。

```sh
python3 -I -S -B scripts/repo_steward.py contract --root . --entry AGENTS.md --lang zh
# 审阅并合并一次带标记的约定后再检查
python3 -I -S -B scripts/repo_steward.py contract --root . --entry AGENTS.md --lang zh --check
```

只复制起止标记之间的内容，保留两行标记。项目专属细节写在标记外。已有等价约定时直接复用。省略 `--lang zh` 时默认使用英文。CLI 全程只读。

检查会比对标记内的文字和解析后的项目规则指纹。规则或模板变化时，重新预览并只替换已核准的区块。建议在 CI 中固定 CLI 版本。文本检查通过后，再开一个新会话，不提技能名，请智能体保留一次性探针和日志，确认两者放在同一任务临时目录，且与正式结果分开。

<a id="place"></a>
### 📂 选择文件位置

> $repo-steward 给 API 包补一个超时回归测试，沿用包里已有的测试目录。

用 `--module packages/api` 限定所属模块。若 `place` 返回 `ambiguous`，结合调用方和包内惯例核对 `existing` 的同名文件或 `candidates` 的候选路径。根级集成测试和包内单测可以并存。

当 `basis` 为 `fallback` 时，CLI 在已有项目中没找到目录先例，或没找到指定模块。即使只列出一个 `tests/test_io.py`，也要先检查测试发现规则。假如包内测试由 `checks/` 收集，就沿用该目录，按需用 `snapshot --root . --new packages/api/checks/test_io.py --json` 记录基线。[选址示例 →](references/file-placement.md)

普通原位编辑只需看差异和相关测试。已有明确先例的低风险新增，先核实目标空闲，收尾核对实际写入路径。需要执行明确规则、迁移文件、涉及多人共享或敏感内容时保留完整检查。

给单个文件选址时，`place --root . --purpose test --name test_io.py --snapshot --json` 可同时记录基线。确认候选合适且输出包含 `states` 后，将整份 JSON 传给 `check --baseline -`，用 `--path` 指定同一路径。快照不授予覆盖已有文件的权限。

<a id="check"></a>
### 🔎 只检查本次改动

短期探索优先用内存或标准输入。跨步骤复用的文件用 `place --root . --purpose temp --task timeout --name probe.py` 选址，默认放在 `.tmp/timeout/probe.py`。请确认忽略规则。CLI 不会自动创建或清理目录。

用 `place --root . --purpose handoff` 定位交接入口。项目根维护一份 [HANDOFF.md](HANDOFF.md)，记录当前进度、已完成、未解决问题和下一步。已有等价入口时复用。只读体检直接在对话中交接。

**已经选好位置？** 写入前可以一次检查整批路径。每个拟新建文件用一次 `--new`，只需记录当前状态的文件用 `--path`。

```sh
python3 -I -S -B scripts/repo_steward.py snapshot --root . --new tests/test_io.py --new .tmp/io/probe.py --path README.md --json
```

目标被占用、受保护、路径相互冲突或违反 `deny_root`、`only_in` 时，整批预检失败。查看 `conflicts`，调整后重试。`local_only` 列出命中 `deny_tracked` 的新路径，允许留在本地。预检通过后返回 `states`。工具不会锁定路径或安装钩子。

收尾时把这份 JSON 传给 `check`，每个实际改动的文件传一次 `--path`，包括已忽略的产物和移动前后的路径。快照只传 `--path` 时仅记录状态。没有基线时检查只给提示。

<details>
<summary>把写前快照留在内存中 · Bash 和 PowerShell 7</summary>

在 Repo Steward 源码根目录运行。也可以跳过编辑步骤，直接观察文件未变化时的结果。

```bash
cli=scripts/repo_steward.py
before=$(python3 -I -S -B "$cli" snapshot --root . --path tests/test_io.py --json)
# 在这里编辑 tests/test_io.py。
printf '%s\n' "$before" | python3 -I -S -B "$cli" check --root . --path tests/test_io.py --baseline - --json
```

```powershell
$cli = 'scripts/repo_steward.py'
$before = python -I -S -B $cli snapshot --root . --path tests/test_io.py --json
# 在这里编辑 tests/test_io.py。
$before | python -I -S -B $cli check --root . --path tests/test_io.py --baseline - --json
```

</details>

用 `--ref` 指定确认可公开的文档。如果要检查已修改文档的出站链接，同时传入 `--path`。仅作为引用方的文档，检查器只核对其中指向本次路径的链接。[任务边界 →](references/lifecycle.md)

**提交前**，可在可信 Git 仓库运行 `python3 -I -S -B scripts/repo_steward.py check --root . --staged`。它按当前工作区的规则检查相对 HEAD 新加入索引的路径，包括改名目标和其他人已暂存的文件。未暂存或仅在本地被忽略的文件仍需按任务检查。工具不自动安装钩子。

<a id="audit"></a>
### 🗂️ 只读体检

运行 `audit --root . --map --json` 查看 `map.structure`，核对交接文件、文档集中目录、极短文件和过深目录。整合前核实读者、生成器和引用方。独立资料可通过索引聚合。

从项目根起算，主干尽量控制在 3 层。可选策略字段 `"max_depth": 5` 将提醒阈值设为 3 至 5。数据、日志、评测记录和常见产物目录除外。拟写路径超出阈值时返回 `depth_advice`，不强制阻断。

运行 `audit --root .` 获取简报，加 `--json` 查看所有发现、跳过项和错误。同名文件只是排查线索，合并前先核实各自的职责和调用方。

```sh
python3 -I -S -B scripts/repo_steward.py audit --root . --map --ref README.md --ref SKILL.md --json
```

`map.areas` 区分项目配置和目录名称线索。`map.links` 展示指向可见文件的 Markdown 本地链接。`map.identical` 仅对 `--ref` 指定的非空白文本进行字节比对。即使内容相同，也要核实各自的使用方。

Git 模式下，同名和版本副本提示会排除被忽略的顶层 `.tmp`、`.cache`、`logs`、`dist`、`release`、`build` 和 `out` 目录中的未跟踪文件。明确规则仍然生效。

**位于上级 Git 内的项目**。上级可信时，可用 `audit --root work/paper --parent-git work --map --json`。可选的 `parent_coverage` 仅对比该项目的可见文件和上级索引。先核实缺失旧址和未跟踪的源码，再判断能否恢复。该检查无法验证备份。

**科研项目**。逐个指定已核实可读的文本，例如 `audit --root paper --map --ref index.html --ref main.tex --ref intro.tex --ref refs.bib --json`。用 `map.entries` 查项目指令入口，结合 `map.separate_entries` 复核不同论文工程的同名文件。`map.publications` 检查静态 HTML 本地链接、LaTeX 明文引用和常见文献键。注意 `skipped` 和 `incomplete`，`unresolved` 为 null 表示未完成外部文献键核对。工具不会启动浏览器或编译器，结果供复核。

存在 `.workspace/` 时，自动范围只覆盖顶层和可选登记文件 `.workspace/projects.json`。登记格式为 `{"projects":[{"path":"app"}]}`。要深入某个项目，用 `--root` 指向该项目根。

<a id="consolidate"></a>
### 📚 整合 Markdown

> 对比两份指南，保留例外条款和出处，并列展示有冲突的要求，给出统一的阅读顺序。保留原稿不动。

```sh
python3 -I -S -B scripts/repo_steward.py consolidate --root . --source ops.md --source notes.md --ref README.md --json
```

将示例文件名替换为项目实际路径。结合 `shared`、`unique`、`similar` 中的行号查阅原文。相近的表述可能有不同的阈值或相反的指令，要核实生效范围和依据。

加 `--draft merged.md` 对照独立草稿。CLI 比较非空行、围栏代码块、最近的标题和简单行内链接目标。原文缺失、所在章节变化或链接丢失时提示复核，合理改写也可能触发。即使检查通过，仍要审阅 `added` 中的新增主张。核对语义、锚点和调用方之前保留原稿。该命令全程只读。

<a id="plan"></a>
### 🔀 预览文件迁移

**升级提示**　0.9.x 的迁移计划需要在移动前重新生成并复核。若已移动，请对照原件和已保存的引用清单逐项核实。

用 `--move` 指定来源和目标，重复传 `--ref` 列出已知引用方。即使命令执行成功，也要检查每一行的 `status` 和 `conflicts`。

<details>
<summary>预览文档迁移并复核计划 · PowerShell 7</summary>

```powershell
$cli = 'scripts/repo_steward.py'
$plan = python -I -S -B $cli plan --root . --move README.zh-CN.md docs/guide.md --ref README.md --ref README.zh-CN.md --json
$verified = $plan | python -I -S -B $cli plan --root . --verify - --json
$verified | ConvertFrom-Json | Select-Object -ExpandProperty moves
```

预览时计算源文件的 SHA-256。复核时检查源文件、目标和已指定的引用方是否变化。示例会将两份 README 都保留在原位。

仅当整批复核通过时，复核结果才包含移动两端和已核对引用方的 `states`。保留执行前的完整结果，收尾时作为 `check --baseline -` 的输入，仅列实际改动路径。初始预览或复核失败的结果不能充当基线。

经授权完成纯搬迁后，运行 `$verified | python -I -S -B $cli plan --root . --after - --json`。检查旧址是否空闲、目标字节是否一致、核对范围内的链接是否有效。预览时将要移动的 Markdown 源文件也列为 `--ref`，可发现搬迁后仍能打开却指向其他文件的相对链接。另行审阅引用方改动和可能的旧址引用。

</details>

预览时通过 `--ref` 提供已核实可读的引用方。`plan --after` 会核对 Markdown 单行内联链接和图片、静态 HTML 链接以及 JSON 中精确匹配的项目相对路径值，比较预期目标与出现次数。支持 `[指南](<user guide.md> "快速入门")` 这类写法。即使链接能打开，也应复核 `missing_references`。引用式链接、锚点、动态调用和合并后的内容需要单独验收。

CLI 不会移动、删除、暂存或提交文件。由获得授权的人或 Agent 执行迁移并同步更新引用。简单的 Markdown 链接检查无法验证锚点、动态导入或外部调用。[验证与回退 →](references/audit-and-repair.md)

<a id="policy"></a>
## 项目规则与退出码

如需启用项目规则，将[规则模板](assets/policy-template.json)按需调整后保存为目标根目录的 `.repo-steward.json`。只有 `"version": 1` 必填。规则变更需单独复核，会使旧快照和迁移计划失效。下一批写入前重新记录基线。

<details>
<summary>规则示例与路径匹配方式</summary>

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

| 字段 | 用途 |
| --- | --- |
| `deny_root` | 检查根目录新增文件是否匹配禁止模式 |
| `only_in` | 匹配文件名后，要求文件位于指定项目相对目录之一。命中多条模式时须逐条满足。 |
| `deny_tracked` | 检查新加入 Git 索引的文件 |
| `protect` | 在内置保护范围外增加受保护路径 |
| `locations` | 按用途指定相对于项目或模块的目录 |

使用正斜杠。末尾的 `/` 表示固定目录树。其他模式中，无斜杠时匹配文件名，有斜杠时匹配完整相对路径。通配符 `*` 可跨目录。保护规则忽略大小写，禁止规则区分大小写。

</details>

| 退出码 | 含义 |
| --- | --- |
| `0` | 命令完成。仍需查看建议、跳过项和计划冲突。 |
| `1` | 写前冲突、新增明确违规、`plan --after` 验证失败、`consolidate --draft` 提示复核、契约标记异常，或 `contract --check` 发现约定缺失或过期。 |
| `2` | 参数、规则或输入无效。 |
| `3` | 检查不完整，查看具体错误。 |

## 参与贡献

[贡献指南](CONTRIBUTING.md) · [安全与隐私](SECURITY.md) · [MIT 许可证](LICENSE)

运行 `python3 -I -S -B -X utf8 tests/test_steward.py -v` 测试 CLI。欢迎使用中文或英文提交问题和合并请求。
