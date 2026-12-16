"""Read-only repository placement and review tools. Python 3.10+, stdlib."""
import argparse
from collections import Counter, defaultdict
import fnmatch
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import posixpath
import re
import stat
import subprocess
import sys
from urllib.parse import unquote

VERSION = "1.0.0"
# Bump when the set of references recorded before relocation changes.
PLAN_FORMAT = 2
POLICY = ".repo-steward.json"
OUTPUT_DIRS = ("dist", "release", "build", "out", ".tmp", ".cache", "logs")
DEVICES = re.compile(r"(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])", re.I)
EXCLUDED = {".git", ".hg", ".svn", "node_modules", "vendor", "third_party",
            "third-party", ".venv", "venv", "__pycache__", ".tox"}
DATA = {"runs", "reports", "data", "datasets", "dataset", "raw", "raw_data",
        "models", "checkpoints", "database", "db", "sessions", "annotations",
        "results", "evidence", "experiments", "artifacts", "outputs", "评测证据"}
PRIVATE = re.compile(
    r"(^|[._-])(env|secrets?|private|credentials?|tokens?|passwords?|keys?|"
    r"auth|local|id_rsa|id_ed25519|id_ecdsa|ssh|aws|netrc|npmrc|pypirc|envrc|"
    r"apikey|accesskey|clientsecret|serviceaccount|privatekey|passwd|settings|"
    r"pem|pfx|p12|crt|cer|jks|kube|keystore)([._-]|$)|密钥|凭据|私有")
LOCATIONS = {
    "temp": [".tmp"], "log": ["logs"], "cache": [".cache"],
    "test": ["tests", "test", "__tests__"], "tool": ["tools", "scripts", "script"],
    "source": ["src", "lib", "app"], "doc": ["docs", "doc"],
    "asset": ["docs/assets", "docs/images"], "evidence": ["runs", "evidence"],
    "entry": [""], "summary": [""], "handoff": [""],
}
DESIGNS = {
    "small": [("<entry>", "按实际语言、框架和调用方确认入口")],
    "software": [("src/", "业务实现"), ("tests/", "已有回归需求时增加")],
    "monorepo": [("packages/", "独立包各自维护源码、测试和声明")],
    "agent": [(".agents/skills/", "可复用技能与配套资源")],
    "research": [("src/", "分析与复现"), ("data/", "原始数据，单独保护")],
    "eval": [("evals/", "评测定义和执行"), ("runs/", "按运行留存原始证据")],
    "docs": [("README.md", "阅读入口"), ("docs/", "多篇内容时分主题")],
    "workspace": [("<project>/", "独立项目，分别确认环境和边界")],
}


def relative(s):
    if not isinstance(s, str):
        raise ValueError("需要相对路径")
    s = s.replace("\\", "/")
    for part in s.split("/"):
        if (not part or part.endswith((".", " ")) or re.search(r'[:*?"<>|\x00-\x1f]', part)
                or DEVICES.fullmatch(part.partition(".")[0].rstrip())):
            raise ValueError("路径越界或包含不安全的文件名")
    return s


def matches(path, patterns):
    for pat in patterns:
        if pat.endswith("/"):
            if path == pat[:-1] or path.startswith(pat):
                return pat
        elif fnmatch.fnmatchcase(path.split("/")[-1] if "/" not in pat else path, pat):
            return pat
    return None


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("JSON 键重复")
        out[k] = v
    return out


def parse_policy(raw):
    p = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(p, dict) or type(p.get("version")) is not int or p["version"] != 1
            or p.keys() - {"version", "protect", "deny_root", "deny_tracked", "locations", "only_in", "max_depth"}):
        raise ValueError("规则版本或字段无效")
    if type(p.get("max_depth", 5)) is not int or not 3 <= p.get("max_depth", 5) <= 5:
        raise ValueError("max_depth 需要 3 至 5 的整数")
    for key in ("protect", "deny_root", "deny_tracked"):
        pats = p.get(key, [])
        if not isinstance(pats, list):
            raise ValueError("规则需要路径数组")
        for pat in pats:
            if (not isinstance(pat, str) or re.search(r"[\[\]\\?]", pat)
                    or (key == "deny_root" and "/" in pat)
                    or (pat.endswith("/") and "*" in pat)):
                raise ValueError("路径模式无效")
            relative(pat.removesuffix("/").replace("*", "x"))
    locations = p.get("locations", {})
    if not isinstance(locations, dict) or locations.keys() - LOCATIONS.keys() or {"summary", "handoff"} & locations.keys():
        raise ValueError("locations 无效")
    for location in locations.values():
        relative(location)
    routes = p.get("only_in", {})
    if not isinstance(routes, dict):
        raise ValueError("only_in 需要文件名模式到目录列表的映射")
    for pattern, dirs in routes.items():
        if (re.search(r"[/\[\]\\?]", pattern) or not isinstance(dirs, list) or not dirs):
            raise ValueError("only_in 需要文件名模式和非空目录列表")
        relative(pattern.replace("*", "x"))
        for folder in dirs:
            if not isinstance(folder, str) or "\\" in folder:
                raise ValueError("only_in 目录需要正斜杠")
            relative(folder.removesuffix("/"))
    return p


def misplaced(path, policy):
    """Every applicable filename pattern needs an allowed project-relative subtree."""
    for pattern, dirs in policy.get("only_in", {}).items():
        if matches(path, [pattern]) and not any(path.startswith(d.rstrip("/") + "/") for d in dirs):
            yield pattern, dirs


def linked(path, info, *, check_mount=True):
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (check_mount and stat.S_ISDIR(info.st_mode) and os.path.ismount(path)))


def protection(name):
    name = name.casefold()
    if name in EXCLUDED:
        return "边界或依赖目录"
    if PRIVATE.search(name):
        return "敏感路径"
    if name in DATA or name.endswith((".db", ".sqlite", ".sqlite3", ".pt", ".onnx",
                                      ".safetensors", ".bin", ".ckpt", ".pth", ".db-wal")):
        return "持久数据"
    if name in {"source-manifest.json", "release-manifest.json"}:
        return "发布清单"
    return None


class Project:
    def __init__(self, root, no_git=False):
        self.root = Path(os.path.abspath(root))
        for parent in [*reversed(self.root.parents), self.root]:
            info = parent.lstat()
            # A project can live on a mounted volume. Only traversal below
            # the explicit root needs a mount check. Still reject linked roots.
            if not stat.S_ISDIR(info.st_mode) or linked(parent, info, check_mount=False):
                raise ValueError("根路径含链接或非目录，请核实项目边界")
        self.policy = {}
        self.skips = {}
        self.errors = []
        self.git = False
        self.names = {}
        kind = self.inspect(POLICY)
        if kind == "file":
            self.policy = parse_policy(self.read(POLICY))
        elif kind != "missing":
            raise ValueError("无法安全读取项目规则")
        if no_git:
            return
        dot = self.root / ".git"
        try:
            info = dot.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(info.st_mode) or linked(dot, info):
            self.errors.append("Git 元数据是链接或外部工作树，未查询")
        else:
            self.git = True

    def entries(self, parent):
        if parent not in self.names:
            names = defaultdict(list)
            for name in os.listdir(parent):
                names[name.casefold()].append(name)
            self.names[parent] = names
        return self.names[parent]

    def inspect(self, path, *, allow_data=False):
        """Classify each component without following a link or entering a nested repo."""
        parts = relative(path).split("/")
        target = self.root
        kind = "dir"
        for i, name in enumerate(parts):
            prefix = "/".join(parts[:i+1])
            reason = protection(name)
            if allow_data and reason == "持久数据":
                reason = None
            if matches(prefix.casefold(), [p.casefold() for p in self.policy.get("protect", [])]):
                reason = "项目保护规则"
            if reason:
                self.skips[prefix] = reason
                return "protected"
            try:
                if kind == "file":
                    self.skips[prefix] = "父路径为文件"
                    return "blocked"
                if kind == "missing":
                    continue
                names = self.entries(target).get(name.casefold(), [])
                if names and names != [name]:
                    self.skips[prefix] = "大小写碰撞"
                    return "blocked"
                target = target / name
                try:
                    info = target.lstat()
                except FileNotFoundError:
                    kind = "missing"
                    continue
                if not names:
                    self.skips[prefix] = "非规范别名或目录已变化"
                    return "blocked"
                if linked(target, info):
                    self.skips[prefix] = "链接、联接或挂载"
                    return "blocked"
                if stat.S_ISDIR(info.st_mode):
                    try:
                        (target / ".git").lstat()
                    except FileNotFoundError:
                        pass
                    else:
                        self.skips[prefix] = "嵌套 Git"
                        return "blocked"
                    kind = "dir"
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    kind = "file"
                else:
                    self.skips[prefix] = "特殊文件或硬链接"
                    return "blocked"
            except OSError:
                self.errors.append(f"{prefix} 无法检查")
                return "blocked"
        return kind

    def read(self, path, *, binary=False):
        if self.inspect(path) != "file":
            raise ValueError("文件不可读取")
        with (self.root / path).open("rb") as f:
            raw = f.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024 or b"\0" in raw:
            raise ValueError("超出文本范围")
        return raw if binary else raw.decode("utf-8-sig")

    def walk(self, shallow):
        queue = [""]
        while queue:
            parent = queue.pop()
            try:
                names = sorted(os.listdir(self.root / parent))
            except OSError:
                self.errors.append(f"{parent or '.'} 无法列出")
                continue
            for name in names:
                path = posixpath.join(parent, name)
                if "\\" in name:
                    self.errors.append(f"{parent} 含非便携路径")
                    continue
                try:
                    kind = self.inspect(path)
                except ValueError:
                    self.errors.append(f"{path} 非便携路径")
                    continue
                if kind == "dir" and not shallow:
                    queue.append(path)
                yield path, kind

    def run_git(self, *args, worktree=None, stdin=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        # Never let a malformed repository fall back to a parent backup checkout.
        tree = worktree or self.root
        env.update(GIT_DIR=str(tree / ".git"), GIT_WORK_TREE=str(tree))
        env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        # check-ignore rejects --literal-pathspecs. Use fixed directory names
        # or NUL-separated project filenames on stdin.
        ignore = args[0] == "check-ignore"
        options = [] if ignore else ["--literal-pathspecs"]
        proc = subprocess.run(
            ["git", *options, "-c", "core.fsmonitor=false",
             "-c", "core.untrackedCache=false", *args],
            cwd=self.root, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None, timeout=20)
        if ignore and proc.returncode == 1:
            return []
        if ignore and proc.returncode == 0 and stdin is None:
            return proc.stdout.decode("ascii").splitlines()
        proc.check_returncode()
        return [os.fsdecode(p) for p in proc.stdout.split(b"\0") if p]

    def parent_coverage(self, parent, states):
        """Read the nearest enclosing index, always with the project as Git's cwd."""
        tree = Path(os.path.abspath(parent))
        if tree not in self.root.parents:
            raise ValueError("--parent-git 需要项目的上级目录")
        for path in [self.root, *self.root.parents]:
            try:
                dot = path / ".git"
                info = dot.lstat()
            except FileNotFoundError:
                if path == tree:
                    raise ValueError("指定上级没有 Git 元数据")
                continue
            if path != tree or not stat.S_ISDIR(info.st_mode) or linked(dot, info):
                raise ValueError("不可跨越独立仓库、链接或外部工作树")
            break
        visible = {p for p, s in states.items() if s["kind"] == "file"}
        try:
            indexed = set(self.run_git("ls-files", "-z", "--cached", "--", ".", worktree=tree))
            other = visible - indexed
            names = b"".join(os.fsencode(p) + b"\0" for p in sorted(other))
            ignored = set(self.run_git("check-ignore", "-z", "--stdin", "--no-index",
                                       worktree=tree, stdin=names)) if names else set()
        except (OSError, subprocess.SubprocessError):
            self.errors.append("上级 Git 索引或忽略规则不可用")
            return None
        for p, state in states.items():
            state["tracked"] = p in indexed
            if p in ignored and p.split("/")[0] in OUTPUT_DIRS:
                state["ignored_output"] = True
        missing = []
        for p in sorted(indexed - visible):
            try:
                if "\\" not in p and self.inspect(p) == "missing":
                    missing.append(p)
            except ValueError:
                self.errors.append("索引包含非便携路径")
        return dict(indexed=len(indexed), tracked_visible=len(visible & indexed),
                    missing=missing, untracked=sorted(other - ignored), ignored=sorted(other & ignored))

    def staged_additions(self):
        """Read index names only, including destinations of renames and the first commit."""
        if not self.git:
            self.errors.append("暂存区检查需要独立 Git 根目录")
            return {}
        try:
            if self.run_git("ls-files", "--unmerged", "-z"):
                self.errors.append("索引有未解决的冲突")
                return {}
            names = self.run_git("diff", "--cached", "--no-renames", "--no-ext-diff",
                                 "--no-textconv", "--diff-filter=A", "--name-only", "-z", "--")
            states = {}
            for name in names:
                if relative(name) != name:
                    raise ValueError("非便携路径")
                states[name] = {"kind": "file", "tracked": True, "git": "A "}
            return states
        except (ValueError, OSError, subprocess.SubprocessError):
            self.errors.append("无法完整读取暂存新增路径")
            return {}

    def versions(self, states, audit=False):
        if not self.git:
            return
        paths = [p for p, s in states.items() if s["kind"] in ("file", "missing", "protected")]
        try:
            if audit:
                for p in self.run_git("ls-files", "-z"):
                    if p in states:
                        states[p]["tracked"] = True
                for state in states.values():
                    state.setdefault("tracked", False)
                outputs = [p + "/" for p in OUTPUT_DIRS
                           if states.get(p, {}).get("kind") == "dir"]
                if outputs:
                    ignored = tuple(self.run_git("check-ignore", "--no-index", "--", *outputs))
                    for path, state in states.items():
                        if not state["tracked"] and path.startswith(ignored):
                            state["ignored_output"] = True
                return
            for i in range(0, len(paths), 40):
                batch = paths[i:i+40]
                tracked = set(self.run_git("ls-files", "-z", "--", *batch))
                safe = [p for p in batch if states[p]["kind"] != "protected"]
                changes = self.run_git("status", "--porcelain=v1", "-z", "--no-renames",
                                       "--ignore-submodules=all", "--ignored", "-uall", "--", *safe) if safe else []
                codes = {row[3:]: row[:2] for row in changes}
                for p in batch:
                    states[p]["tracked"] = p in tracked
                    if p in safe:
                        states[p]["git"] = codes.get(p, "  ")
        except (OSError, subprocess.SubprocessError):
            self.errors.append("Git 状态不可用，跟踪策略待核实")


def design(project, kind):
    top = set(os.listdir(project.root))
    signals = []
    if kind == "auto":
        manifests = {"package.json", "pyproject.toml", "Cargo.toml", "go.mod", "pom.xml"}
        files = {p for p in top & (manifests | {"SKILL.md", "pnpm-workspace.yaml"})
                 if project.inspect(p) == "file"}
        markers = {".workspace", "packages", "evals", "benchmarks", "probes", "notebooks",
                   "paper", "skills", "docs", *LOCATIONS["source"], *LOCATIONS["tool"], *LOCATIONS["test"]}
        dirs = {p for p in top & markers if project.inspect(p) == "dir"}
        software = (files & manifests) | (dirs & {"src"})
        tests = dirs.intersection(LOCATIONS["test"])
        layout = dirs.intersection(LOCATIONS["source"] + LOCATIONS["tool"])
        if tests and layout:
            software.update(tests | layout)
        evaluation = dirs & {"evals", "benchmarks"}
        if "probes" in dirs:
            evidence = {p for p in top.intersection(LOCATIONS["evidence"])
                        if project.inspect(p, allow_data=True) == "dir"}
            if evidence:
                evaluation.update(evidence | {"probes"})
        signatures = [
            ("workspace", dirs & {".workspace"}),
            ("monorepo", (dirs & {"packages"}) | (files & {"pnpm-workspace.yaml"})),
            ("agent", files & {"SKILL.md"}), ("eval", evaluation),
            ("research", dirs & {"notebooks", "paper"}), ("software", software),
            ("agent", dirs & {"skills"}), ("docs", dirs & {"docs"}),
        ]
        signals = [dict(type=k, markers=sorted(hits)) for k, hits in signatures if hits]
        kind = signals[0]["type"] if signals else "small"
    tree = {}
    alternatives = {}
    for name, purpose in DESIGNS[kind]:
        if kind == "agent" and "SKILL.md" in top and project.inspect("SKILL.md") == "file":
            name, purpose = "SKILL.md", "复用根目录技能入口，按需维护配套资源"
        if kind == "eval" and name == "evals/":
            name = next((d + "/" for d in ("evals", "benchmarks", "probes")
                         if d in top and project.inspect(d) == "dir"), name)
        if kind == "eval" and name == "runs/":
            name = directory(project, "", "evidence") + "/"
        for role, options in LOCATIONS.items():
            if name.rstrip("/") in options and role in ("source", "test", "doc"):
                choices = directories(project, "", role)
                if len(choices) > 1:
                    alternatives[role] = choices
                    name = f"<{role}>"
                    purpose += "，先核实 " + " / ".join(choices) + " 的职责"
                else:
                    name = choices[0] + "/"
                break
        if kind == "small":
            scripts = [n for n in sorted(top) if n.endswith((".py", ".js", ".ps1", ".sh"))
                       and project.inspect(n) == "file"]
            if len(scripts) == 1:
                name = scripts[0]
            elif scripts:
                alternatives["entry"] = scripts
        tree[name] = purpose
    return dict(type=kind, tree=tree, signals=signals, alternatives=alternatives,
                note="仅预览，复用已有入口，按实际交付物增设目录")


def contract(project, layout):
    """Draft only. Never enable examples or overwrite a project's existing rules."""
    kind = layout["type"]
    scope = "按包确定归属，测试和工具随包维护" if kind == "monorepo" else "按调用方确定归属，优先更新已有文件"
    if kind == "workspace":
        scope = "先选独立项目，在项目内读取约定；工作空间根只维护跨项目入口"
    lines = [scope + "。新增顶层目录前说明职责和使用方。"]
    lines.extend(f"{path} 负责{role}。" for path, role in layout["tree"].items())
    if kind != "workspace":
        lines.append(f"主干尽量在 3 层内，超过 {project.policy.get('max_depth', 5)} 层复核。数据、日志和评测记录除外。")
        lines.append("交接时更新根目录 HANDOFF.md，记录当前进展、已完成、未解决问题和下一步。")
        dirs = {role: directory(project, "", role) for role in ("temp", "log", "cache")}
        lines.append(f"一次性脚本和随附日志放 {dirs['temp']}/<task>/，普通运行日志放 {dirs['log']}/，"
                     f"可重建缓存放 {dirs['cache']}/。三者默认留在本地。")
    lines.extend([
        "源码、测试和可公开的文档纳入版本管理。数据和证据保留，凭据不入库。",
        "写前记录本次路径，收尾核对新增、移动两端与引用。旧文件先预览，授权后分批迁移并保留回退依据。",
    ])
    if project.policy:
        lines.append(f"遵守 {POLICY} 中的现行规则。")
    return lines


BLOCK_START = "<!-- repo-steward:begin -->"
BLOCK_END = "<!-- repo-steward:end -->"


def instruction_block(policy, lang):
    # Keep untrusted project names and policy values out of agent instructions.
    depth = policy.get("max_depth", 5)
    if lang == "zh":
        lines = [
            "### 文件归属",
            f"接手先读 HANDOFF.md，交接时原位更新进展、已完成、问题和下一步。主干尽量 3 层，超过 {depth} 层复核，数据、日志、评测记录除外。",
            "新建或移动文件前，先查所属模块、调用方和已有维护入口。测试沿用本包布局。",
            "一次性脚本和随附日志放在同一任务临时目录，默认用 `.tmp/<task>/`。保留正式运行证据。",
            "归属不清或跨模块迁移时，如有 Repo Steward 可用它核对路径。收尾只核对本次改动和受影响的引用。",
        ]
        rule = "先读项目根的 `.repo-steward.json`。按其路径、保护和跟踪规则执行，临时目录优先采用 `locations.temp`。"
    else:
        lines = [
            "### File placement",
            "Read HANDOFF.md on resuming work. Update progress, completed work, open issues and next steps at handoff.",
            f"Aim for three directory levels and review beyond {depth}, excluding data, logs and evaluation records.",
            "Before adding or moving files, check the owning module, callers and existing files. Follow the package's test layout.",
            "Keep one-off scripts and their logs together under a task directory, defaulting to `.tmp/<task>/`. Preserve run evidence.",
            "For unclear ownership or cross-module moves, use Repo Steward if available. Review only your changes and affected references.",
        ]
        rule = ("Read `.repo-steward.json` at the project root first. Respect its placement, protection and tracking rules. "
                "Use `locations.temp` for the temporary directory when configured.")
    if policy:
        canonical = json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
        lines.insert(1, rule)
        lines.append(f"<!-- policy-sha256 {hashlib.sha256(canonical).hexdigest()} -->")
    return "\n".join([BLOCK_START, *lines, BLOCK_END])


def inspect_contract(project, args):
    """Compare one opt-in instruction block without echoing the entry's contents."""
    entry = args.entry
    if entry == POLICY:
        raise ValueError("项目规则文件不能作为指令入口")
    result = dict(entry=entry, lang=args.lang, status="unreadable")
    kind = project.inspect(entry)
    if kind == "missing":
        status = "missing"
    elif kind == "file":
        try:
            text = project.read(entry).replace("\r\n", "\n")
        except (OSError, ValueError):
            project.errors.append("无法读取入口，请核实文件大小、编码和权限")
            return result
        markers = re.findall(r"<!--\s*repo-steward\s*:", text, re.I)
        lines = text.split("\n")
        if not markers:
            status = "absent"
        elif (len(markers) != 2 or lines.count(BLOCK_START) != 1 or lines.count(BLOCK_END) != 1
              or lines.index(BLOCK_START) > lines.index(BLOCK_END)):
            status = "invalid"
        else:
            block = "\n".join(lines[lines.index(BLOCK_START):lines.index(BLOCK_END)+1])
            status = "current" if block == instruction_block(project.policy, args.lang) else "drift"
    else:
        project.errors.append("入口受保护、存在边界冲突或不是普通文件")
        return result
    result["status"] = status
    if not args.check and status in ("missing", "absent", "drift"):
        result["block"] = instruction_block(project.policy, args.lang)
    return result


def directories(project, module, role):
    override = project.policy.get("locations", {}).get(role)
    if override:
        return [relative(override)]
    choices = LOCATIONS[role]
    existing = [name for name in choices if name and
                project.inspect(posixpath.join(module, name), allow_data=role == "evidence") == "dir"]
    return existing or choices[:1]


def directory(project, module, role):
    return directories(project, module, role)[0]


def place(project, args):
    role = args.purpose
    if role == "summary":
        return {"action": "直接回复，长期结论更新已有文档"}
    if role == "handoff":
        if args.module or args.name not in (None, "HANDOFF.md"):
            raise ValueError("交接使用项目根 HANDOFF.md")
        args.name = "HANDOFF.md"
    name = relative(args.name)
    if "/" in name:
        raise ValueError("name 仅允许文件名")
    module = relative(args.module) if args.module else ""
    if module and project.inspect(module) not in ("dir", "missing"):
        return {"action": "暂停，核查模块路径与边界", "path": module, "kind": "blocked"}
    folders = directories(project, module, role)
    folder = folders[0]
    base = posixpath.join(module, folder) if folder else module
    if role in ("temp", "evidence"):
        if not args.task or "/" in relative(args.task):
            raise ValueError("临时文件或证据需要单段 --task 标识")
        base = posixpath.join(base, args.task)
    path = posixpath.join(base, name)
    kind = project.inspect(path, allow_data=role == "evidence")
    extra = {}
    if role in ("doc", "tool", "source", "test", "asset"):
        candidates = dict.fromkeys(posixpath.join(module, d, name)
                                   for d in [folder, "", *LOCATIONS[role]])
        existing = [p for p in candidates if project.inspect(p) == "file"]
        if role in project.policy.get("locations", {}):
            extra["configured_path"] = path
        if len(existing) > 1:
            return {"kind": "ambiguous", "existing": existing, "purpose": role,
                    "action": "存在多个同名文件，先核实调用方和维护入口", **extra}
        if not existing and len(folders) > 1:
            options = [posixpath.join(module, d, name) for d in folders]
            allowed = [p for p in options if not any(misplaced(p, project.policy))]
            if len(allowed) != 1:
                return dict(kind="ambiguous", existing=[], candidates=options, purpose=role,
                            action="同类目录不唯一，核对调用方、项目约定和维护入口")
            path = allowed[0]
            kind = project.inspect(path)
        if existing and kind in ("missing", "file"):
            path, kind = existing[0], "file"
            extra["basis"] = "existing"
        elif "configured_path" in extra:
            extra["basis"] = "configured"
        elif kind == "missing":
            if len(folders) > 1:
                extra["basis"] = "only_in"
            elif project.inspect(base) == "dir":
                extra["basis"] = "directory"
            elif matches(name, project.policy.get("only_in", {})) and not any(
                    misplaced(path, project.policy)):
                extra["basis"] = "only_in"
            elif ((module and project.inspect(module) == "missing")
                  or project.entries(project.root / module).keys() - {".git"}):
                # A conventional name is not evidence of ownership in an established module.
                restrictions = dict(misplaced(path, project.policy))
                if restrictions:
                    extra["only_in"] = restrictions
                return dict(kind="ambiguous", basis="fallback", purpose=role, existing=[],
                            candidates=[path], action="缺少本地先例，先核实模块和调用方，勿按默认值新建目录", **extra)
            else:
                extra["basis"] = "empty"
    action = {"missing": "候选新建", "file": "核实是否原位复用，禁止覆盖"}.get(kind, "暂停，核查边界或冲突")
    if role == "evidence" and kind in ("file", "missing"):
        action = "保护证据，核对运行编号与项目约定，禁止覆盖"
    if extra.get("configured_path", path) != path:
        action = "同名文件与配置目录不同，先核实复用，禁止直接新建或覆盖"
    if "/" not in path and matches(path, project.policy.get("deny_root", [])):
        action = "与项目根规则冲突，暂停并核查入口约束"
    restrictions = dict(misplaced(path, project.policy))
    if restrictions:
        extra["only_in"] = restrictions
        action = "候选路径违反 only_in，暂停并核实允许目录"
    return {"path": path, "action": action, "kind": kind, "purpose": role, **extra,
            "git_policy": "待核实，禁止自动入库" if kind in ("protected", "blocked", "dir") else
                          "本地" if role in ("temp", "cache", "log") else
                          "按证据保留策略" if role == "evidence" else "建议版本管理"}


def references(project, refs, hashes=None):
    result = {}
    for path in refs:
        try:
            raw = project.read(path, binary=True)
            result[path] = raw.decode("utf-8-sig")
            if hashes is not None:
                hashes[path] = hashlib.sha256(raw).hexdigest()
        except (OSError, ValueError):
            project.errors.append(f"{path} 引用检查未覆盖")
    return result


# One-line inline links and images. Keep the destination separate from the title.
MD_LINK = re.compile(
    r"!?\[[^\[\]\r\n]*\]\([ \t]*(<[^<>\r\n]+>|(?:[^\s()<>]|\([^()\r\n\s]*\))+)"
    r"""(?:[ \t]+(?:"[^"\r\n]*"|'[^'\r\n]*'|\([^()\r\n]*\)))?[ \t]*\)"""
)
MD_INLINE = re.compile(r"\x60\x60[^\x60\r\n]+\x60\x60|\x60[^\x60\r\n]+\x60|" + MD_LINK.pattern)


def inline_links(raw):
    # The first two alternatives consume common code spans without capturing a URL.
    return (match for match in MD_INLINE.finditer(raw) if match[1])


def markdown_links(text):
    for location, raw in markdown_units("", text, strict=False):
        if location[-1] != "code":
            for match in inline_links(raw):
                yield match[1]


def markdown_url(link):
    return link[1:-1] if link.startswith("<") and link.endswith(">") else link


def link_target(document, link):
    if document.lower().endswith(".md"):
        link = markdown_url(link)
    dest = unquote(re.split(r"[?#]", link)[0]).replace("\\", "/")
    if not dest or dest.startswith("/") or ":" in dest:
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(document), dest))


def callers(path, texts):
    name = posixpath.basename(path)
    stem, ext = posixpath.splitext(name)
    imported = re.compile(r"\b(?:from|import|require)\b[^\n]*\b" + re.escape(stem) + r"\b")
    result = []
    for p, text in texts.items():
        if p == path:
            continue
        if p.lower().endswith(".md"):
            if any(link_target(p, link) == path for link in markdown_links(text)):
                result.append(p)
                continue
            # The displayed label may still contain the old basename after a move.
            text = MD_LINK.sub("", text)
        if name in text or (ext in (".py", ".ts", ".js") and imported.search(text)):
            result.append(p)
    return sorted(result)


def broken_links(project, texts, scope=None):
    for path, content in texts.items():
        if not path.lower().endswith(".md"):
            continue
        for link in markdown_links(content):
            target = link_target(path, link)
            if target in (None, "."):
                continue
            if scope is not None and path not in scope and target not in scope:
                continue
            try:
                if project.inspect(target) == "missing":
                    yield path, target
            except ValueError:
                project.skips[path] = "含越界或复杂链接，需人工核实"


def tracking_risk(path):
    # Classify names only. These exceptions never grant content access.
    parts = path.casefold().split("/")
    name = parts[-1]
    if any(PRIVATE.search(p) or p in ("logs", ".tmp", ".cache") for p in parts[:-1]):
        return True
    if re.fullmatch(r"(?:[\w-]+\.)?\.?env\.(example|sample|template)", name):
        return False
    if re.fullmatch(r"settings\.(example|sample|template)\.(json|toml|ya?ml)", name):
        return False
    if re.search(r"\.(css|scss|tsx?|jsx?)$", name):
        name = re.sub(r"(^|[._-])settings(?=[._-])", r"\1", name)
    if re.search(r"\.(test|spec)\.[cm]?[jt]sx?$", name):
        name = re.sub(r"(^|[._-])(keys|settings)(?=[._-])", r"\1", name)
    return bool(PRIVATE.search(name) or name.endswith(".log"))


def findings(project, states, before, texts, audit, staged=False):
    items = []

    def add(path, rule, impact, advice, *, explicit=False, new=False):
        items.append(dict(path=path, rule=rule, impact=impact, advice=advice,
                          source=POLICY if explicit else "启发式",
                          level="明确违规" if explicit else "建议整理",
                          origin="存量体检" if audit else states.get(path, {}).get("origin", "未知"),
                          block=explicit and new and not audit))

    by_name = defaultdict(list)
    for path, now in states.items():
        old = before.get(path, {})
        kind = now["kind"]
        new = staged or (old.get("kind") == "missing" and not old.get("tracked")
                         and old.get("git", "  ") == "  ")
        if not audit:
            now["origin"] = ("新增" if new and kind == "file" else
                             "已有" if old.get("kind") == "file" else "未知")
        if now.get("tracked"):
            pat = matches(path, project.policy.get("deny_tracked", []))
            if pat:
                add(path, "deny_tracked " + pat, "本地文件进入索引", "复核提交范围和忽略规则",
                    explicit=True, new=staged or (old.get("tracked") is False
                                                 and not old.get("git", "").startswith("D")))
            elif tracking_risk(path):
                add(path, "跟踪风险", "可能提交本地或私有文件", "核实版本管理策略")
        if kind == "missing" and old.get("kind") == "file":
            for caller in callers(path, texts):
                add(path, "旧址引用", f"{caller} 可能仍使用旧址", "核实使用方并更新引用")
        if kind != "file":
            continue
        name = posixpath.basename(path)
        for pattern, dirs in misplaced(path, project.policy):
            add(path, "only_in " + pattern, "文件位于约定目录之外",
                "核实归属后选用 " + "、".join(dirs), explicit=True, new=new)
        if not now.get("ignored_output"):
            by_name[name.casefold()].append(path)
        if "/" not in path:
            pat = matches(path, project.policy.get("deny_root", []))
            if pat:
                add(path, "deny_root " + pat, "违反根目录约定", "按用途移入所属目录",
                    explicit=True, new=new)
            elif re.search(r"^\.?(debug|test\d*|tmp|temp|probe|screenshot)([._-]|$)|总结|\.log$", name, re.I):
                refs = callers(path, texts)
                if refs:
                    now["referenced_by"] = refs
                else:
                    add(path, "根目录散落候选", "可能混淆入口和过程文件", "先查入口，临时用途可选 .tmp/<任务>/")
        if not now.get("ignored_output") and re.search(
                r"([_-](final|copy|v\d+)|最终版|副本)(?=\.[^.]+$|$)", name, re.I):
            add(path, "版本副本候选", "维护入口不清", "与权威版本及发布记录比对")
        if path.startswith(("src/", "lib/")) and name.endswith((".log", ".tmp")):
            add(path, "目录职责", "运行文件混入源码", "核实证据属性，再考虑 logs/ 或 .tmp/")
    for name, paths in by_name.items():
        if len(paths) > 1 and name not in {"index.js", "__init__.py", "readme.md", "package.json", "skill.md"}:
            add(paths[0], "同名候选", "其他位置 " + ", ".join(paths[1:]), "按模块核对职责，勿直接合并")
    for path, target in broken_links(project, texts, None if audit else states):
        add(path, "相对链接", f"目标 {target} 不存在", "核实生成步骤或修正链接")
    return sorted(items, key=lambda item: (not item["block"], item["source"] != POLICY,
                                           item["rule"] not in ("跟踪风险", "相对链接", "旧址引用"), item["path"]))


def vacant(state):
    # A missing worktree file can still be tracked or staged for deletion.
    return (state["kind"] == "missing" and not state.get("tracked")
            and state.get("git", "  ") == "  ")


def preflight(project, states, new):
    """Check proposed creations together, including parents that don't exist yet."""
    conflicts = defaultdict(list)
    local_only = {}
    files = {p.casefold(): p for p in states}
    spelling = {}
    for path in states:
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            key = prefix.casefold()
            first = spelling.setdefault(key, prefix)
            if first != prefix:
                conflicts[path].append(f"路径大小写与 {first} 冲突")
                break
            if i < len(parts) and key in files:
                conflicts[path].append(f"父目录也被列为文件 {files[key]}")
                break
    for path in new:
        if not vacant(states[path]):
            conflicts[path].append("目标已占用、受保护、不可访问或存在 Git 状态")
        if "/" not in path and (pat := matches(path, project.policy.get("deny_root", []))):
            conflicts[path].append("deny_root " + pat)
        for pattern, dirs in misplaced(path, project.policy):
            conflicts[path].append(f"only_in {pattern}，允许目录 " + "、".join(dirs))
        if pat := matches(path, project.policy.get("deny_tracked", [])):
            local_only[path] = pat
    result = dict(new=new, conflicts=dict(conflicts), local_only=local_only)
    if not conflicts and not project.errors:
        result["states"] = states
    return result


class LocalHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []
        self.has_base = False

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if tag == "base" and name == "href":
                self.has_base = True
            elif name in ("src", "href") and value:
                self.targets.append((self.getpos()[0], value.strip()))


def publication_links(project, texts):
    """Use explicit texts for content and the existing inventory for path evidence."""
    issues, skipped, pages, manuscripts = [], [], {}, {}

    def target(doc, line, path, rule):
        try:
            kind = project.inspect(path)
        except ValueError:
            kind = "blocked"
        if kind == "missing" or (kind == "dir" and rule == "LaTeX 引用"):
            issues.append(dict(path=doc, line=line, target=path, rule=rule))
        elif kind not in ("file", "dir"):
            skipped.append(dict(path=doc, line=line, reason=kind))
        return kind

    for doc, text in texts.items():
        if not doc.lower().endswith((".html", ".htm")):
            continue
        parser = LocalHTML()
        try:
            parser.feed(text)
            parser.close()
        except (ValueError, AssertionError):
            project.errors.append(f"{doc} HTML 解析不完整")
            continue
        if parser.has_base:
            skipped.append(dict(path=doc, reason="base href"))
            continue
        links = set()
        for line, raw in parser.targets:
            path = link_target(doc, raw)
            if path and path != "." and path not in links:
                links.add(path)
                target(doc, line, path, "HTML 本地链接")
        pages[doc] = len(links)

    sources = {p: re.sub(r"(?<!\\)%[^\n]*", "", t) for p, t in texts.items() if p.lower().endswith(".tex")}
    for main, text in sources.items():
        if not re.search(r"\\documentclass\b", text):
            continue
        queue, seen, inputs, bibs, keys = [main], set(), set(), set(), set()
        incomplete = set()
        while queue:
            doc = queue.pop()
            if doc in seen:
                continue
            seen.add(doc)
            for line, content in enumerate(sources[doc].splitlines(), 1):
                for command, names in re.findall(r"\\(input|include|bibliography|addbibresource)\s*\{([^{}]+)\}", content):
                    is_bib = command in ("bibliography", "addbibresource")
                    ext = ".bib" if is_bib else ".tex"
                    for name in names.split(",") if command == "bibliography" else [names]:
                        name = name.strip()
                        if not name or any(c in name for c in "\\#$") or name.startswith("/") or ":" in name:
                            skipped.append(dict(path=doc, line=line, reason="dynamic or absolute"))
                            incomplete.add(doc)
                            continue
                        if not name.lower().endswith(ext):
                            name += ext
                        path = posixpath.normpath(posixpath.join(posixpath.dirname(main), name))
                        (bibs if is_bib else inputs).add(path)
                        kind = target(doc, line, path, "LaTeX 引用")
                        if kind != "file" or path not in texts:
                            incomplete.add(path)
                        elif not is_bib:
                            queue.append(path)
                for group in re.findall(r"\\(?:cite\w*|parencite|textcite)\*?(?:\s*\[[^\]]*\])*\s*\{([^{}]*)\}", content):
                    keys.update(k.strip() for k in group.split(",") if k.strip() and "\\" not in k)
        unresolved = None
        if bibs and not incomplete:
            defined = {k for path in bibs for k in re.findall(
                r"(?im)^\s*@\w+\s*[{(]\s*([^,\s]+)\s*,", texts[path])}
            unresolved = sorted(keys - defined)
            for key in unresolved:
                issues.append(dict(path=main, target=key, rule="BibTeX 引用键"))
        manuscripts[main] = dict(inputs=sorted(inputs), bibliographies=sorted(bibs), citation_count=len(keys),
                                 unresolved=unresolved, incomplete=sorted(incomplete))
    return dict(html=pages, manuscripts=manuscripts, issues=issues, skipped=skipped)


def project_evidence(states, texts, publications):
    files = {p for p, s in states.items() if s["kind"] == "file"}
    root = sorted(p for p in files if "/" not in p)
    instructions = [p for p in root if p.lower() in ("agents.md", "claude.md", "gemini.md")]
    entries = dict(readmes=[p for p in root if p.lower().startswith("readme.") or p.lower() == "readme"],
                   instructions=instructions, policy=POLICY in root,
                   numbered_notes=[p for p in root if re.match(r"^\d+[-_ ].*\.md$", p, re.I)],
                   standard_blocks=[p for p in instructions if BLOCK_START in texts.get(p, "")
                                    and BLOCK_END in texts[p]])
    owners = {}
    for main, info in publications["manuscripts"].items():
        folder = posixpath.dirname(main)
        if not folder:
            continue
        for path in [main, *info["inputs"], *info["bibliographies"]]:
            if path in files:
                owners.setdefault(path, set()).add(main)
        for path in files:
            if posixpath.dirname(path) == folder and posixpath.basename(path).lower().startswith("build."):
                owners.setdefault(path, set()).add(main)
    by_name = defaultdict(list)
    for path, roots in sorted(owners.items()):
        if len(roots) == 1:
            by_name[posixpath.basename(path).casefold()].append(dict(path=path, entry=next(iter(roots))))
    parallel = [rows for rows in by_name.values() if len({r["entry"] for r in rows}) > 1]
    pairs = sorted(p for p in files if p.endswith(".md") and p[:-3] + ".pdf" in files)
    return dict(entries=entries, separate_entries=parallel, markdown_pdf_pairs=pairs)


NON_TRUNK = set(OUTPUT_DIRS) | DATA | {"deps", "dependencies", "cache", "tmp", "log",
                                       "eval-results", "eval_runs", "eval-runs", "coverage", "generated"}


def trunk_depth(path, policy):
    """Count parent directories below the project root. Exemptions apply only to layout hints."""
    parts = path.casefold().split("/")[:-1]
    if NON_TRUNK.intersection(parts):
        return None
    for role in ("temp", "cache", "log", "evidence"):
        custom = policy.get("locations", {}).get(role)
        if custom and "/" + relative(custom).casefold() + "/" in "/" + path.casefold():
            return None
    return len(parts)


def depth_advice(paths, policy):
    limit = policy.get("max_depth", 5)
    return {p: depth for p in paths if (depth := trunk_depth(p, policy)) is not None and depth > limit}


def structure(project, states):
    folders = defaultdict(list)
    depths = {}
    tiny = []
    for path, state in sorted(states.items()):
        if state["kind"] != "file":
            continue
        depth = trunk_depth(path, project.policy)
        if depth is None:
            continue
        folder = posixpath.dirname(path) or "."
        depths[folder] = depth
        if not path.lower().endswith((".md", ".mdx", ".rst", ".adoc")):
            continue
        name = posixpath.basename(path)
        if name.casefold() in {"agents.md", "handoff.md", "readme.md", "skill.md", "index.md"}:
            continue
        try:
            size = (project.root / path).lstat().st_size
        except OSError:
            project.errors.append(f"{path} 无法读取大小")
            continue
        folders[folder].append((path, size))
        if size <= 128:
            tiny.append(path)
    clusters = []
    for folder, docs in folders.items():
        small = [path for path, size in docs if size <= 2048]
        numbered = [p for p, _ in docs if re.match(r"\d+[-_. ]", posixpath.basename(p))]
        if len(small) >= 3 or len(docs) >= 8 or len(numbered) >= 5:
            clusters.append(dict(directory=folder, count=len(docs), small=small, numbered=len(numbered),
                                 paths=[p for p, _ in docs]))
    handoffs = sorted(p for p, s in states.items() if s["kind"] == "file"
                      and posixpath.basename(p).casefold() == "handoff.md" and trunk_depth(p, project.policy) is not None)
    limit = project.policy.get("max_depth", 5)
    return dict(handoffs=handoffs, limit=limit, deepest=max(depths.values(), default=0),
                deep_directories={p: n for p, n in depths.items() if n > limit},
                document_clusters=clusters, tiny_documents=tiny)


def audit_map(project, states, texts, hashes):
    """Describe visible top-level areas. Only explicitly reviewed texts supply content evidence."""
    locations = project.policy.get("locations", {})
    areas = {}
    for path, state in sorted(states.items()):
        if state["kind"] != "file":
            continue
        area = path.split("/", 1)[0] if "/" in path else "."
        if area not in areas:
            areas[area] = dict(files=0, ignored_outputs=0, tracked=0 if "tracked" in state else None,
                               configured={k: v for k, v in locations.items() if relative(v).split("/")[0] == area},
                               hints=[r for r, options in LOCATIONS.items() if area in options])
        row = areas[area]
        row["files"] += 1
        row["ignored_outputs"] += int(state.get("ignored_output", False))
        if state.get("tracked"):
            row["tracked"] += 1
    by_hash = defaultdict(list)
    for path, sha in sorted(hashes.items()):
        if texts[path].strip():
            by_hash[sha].append(path)
    links = {}
    for path, content in texts.items():
        if path.lower().endswith(".md"):
            targets = {link_target(path, link) for link in markdown_links(content)}
            links[path] = sorted(p for p in targets if p in states and states[p]["kind"] == "file")
    return dict(areas=areas, identical=[paths for paths in by_hash.values() if len(paths) > 1],
                links=links)


def review(project, args, previous):
    audit = args.command == "audit"
    staged = args.command == "check" and args.staged
    shallow = audit and (args.scope == "workspace" or
                         (args.scope == "auto" and ".workspace" in project.entries(project.root)))
    result = {}
    if staged:
        if args.no_git or args.path or args.baseline or args.ref:
            raise ValueError("--staged 独立检查完整暂存新增清单，不接受路径、引用、基线或 --no-git")
        states = project.staged_additions()
        result["scope"] = "staged"
    elif audit:
        result["scope"] = "workspace" if shallow else "project"
        states = {p: {"kind": k} for p, k in project.walk(shallow)}
        if shallow:
            result["boundaries"] = [p for p, s in states.items() if s["kind"] == "dir"]
            registry = ".workspace/projects.json"
            if project.inspect(registry) == "file":
                try:
                    entries = json.loads(project.read(registry))["projects"]
                    result["registered"] = [relative(item["path"]) for item in entries]
                except (OSError, KeyError, TypeError, ValueError):
                    project.errors.append("项目登记不可解析")
            if any("/" in ref for ref in args.ref):
                raise ValueError("工作空间仅允许顶层引用文件")
    else:
        paths = args.path or []
        if args.command == "snapshot" and args.new:
            paths = paths + args.new
            if len(set(paths)) != len(paths):
                raise ValueError("每个路径只列一次，不能同时声明为 --path 和 --new")
        states = {p: {"kind": project.inspect(p)} for p in paths}
    if audit and args.parent_git:
        if shallow or args.no_git:
            raise ValueError("--parent-git 只适用于可信项目体检，不可与工作空间模式或 --no-git 混用")
        result["parent_coverage"] = project.parent_coverage(args.parent_git, states)
    elif not shallow and not staged:
        project.versions(states, audit)
    if args.command == "snapshot":
        if args.new:
            return preflight(project, states, args.new)
        return {"states": states}
    before = previous.get("states", {})
    if (previous and not before) or not isinstance(before, dict) or any(
            not isinstance(v, dict) or v.get("kind") not in ("file", "dir", "missing", "blocked", "protected")
            or not isinstance(v.get("git", ""), str) for v in before.values()):
        raise ValueError("无效快照")
    hashes = {} if audit and args.map else None
    texts = references(project, args.ref, hashes)
    if hashes is not None:
        result["map"] = audit_map(project, states, texts, hashes)
        if not shallow:
            publications = publication_links(project, texts)
            result["map"]["publications"] = publications
            result["map"].update(project_evidence(states, texts, publications))
            result["map"]["structure"] = structure(project, states)
    items = findings(project, states, before, texts, audit, staged)
    if audit and args.map and not shallow:
        for issue in publications["issues"]:
            items.append(dict(**issue, source="静态引用", level="待核实", origin="存量体检", block=False,
                              impact="未解析到 " + issue["target"], advice="核实路径、生成步骤和引用范围"))
        items.sort(key=lambda item: item["source"] not in (POLICY, "静态引用"))
    groups = defaultdict(list)
    for item in items:
        groups[item["rule"]].append(item["path"])
    result.update(inspected=len(states), findings=items, top=list(groups)[:3],
                  groups=dict(groups), references=list(texts))
    result["referenced_root"] = {p: s["referenced_by"] for p, s in states.items() if "referenced_by" in s}
    result["ignored_outputs"] = sum(1 for s in states.values()
                                    if s.get("ignored_output") and s["kind"] == "file")
    if not audit:
        result["states"] = states
        result["baseline"] = staged or bool(previous)
        result["unknown"] = [p for p, s in states.items() if s["origin"] == "未知"]
        result["outside_task"] = sorted(before.keys() - states.keys())
    return result


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()


def move_links(project, texts):
    """Resolve simple document links and literal project-relative JSON values."""
    for doc, text in texts.items():
        ext = posixpath.splitext(doc)[1].lower()
        if ext == ".md":
            links = markdown_links(text)
        elif ext in (".htm", ".html"):
            parser = LocalHTML()
            try:
                parser.feed(text)
                parser.close()
            except (ValueError, AssertionError):
                project.errors.append(f"{doc} HTML 解析不完整")
                continue
            if parser.has_base:
                project.skips[doc] = "base href 需单独核实"
                continue
            links = [link for _, link in parser.targets]
        elif ext == ".json":
            try:
                stack = [json.loads(text, object_pairs_hook=unique)]
            except (ValueError, RecursionError):
                project.errors.append(f"{doc} JSON 解析不完整")
                continue
            while stack:
                item = stack.pop()
                if isinstance(item, dict):
                    stack.extend(item.values())
                elif isinstance(item, list):
                    stack.extend(item)
                elif isinstance(item, str):
                    yield doc, item.replace("\\", "/").removeprefix("./")
            continue
        else:
            continue
        for link in links:
            target = link_target(doc, link)
            if target and target != ".":
                yield doc, target


def markdown_units(path, text, *, strict=True):
    """Inventory Markdown with line locations, preserving fenced examples as one unit."""
    section = 0
    fence = None
    buffer = []
    start = 0
    for line, raw in enumerate(text.splitlines(), 1):
        if fence:
            buffer.append(raw)
            if fence.fullmatch(raw):
                yield (path, start, line, section, "code"), "\n".join(buffer)
                fence = None
            continue
        opening = re.match(r"^ {0,3}(\x60{3,}|~{3,})", raw)
        if opening:
            marker = opening[1]
            fence = re.compile(r" {0,3}" + marker[0] + "{" + str(len(marker)) + r",}\s*")
            start, buffer = line, [raw]
        elif raw.strip():
            heading = re.match(r"^ {0,3}#{1,6}(?:\s|$)", raw)
            if heading:
                section = line
            yield (path, line, line, section, "heading" if heading else "text"), raw
    if fence and strict:
        raise ValueError(f"{path} 含未闭合代码围栏，请核实原文")


def similar_units(candidates, draft):
    """Bounded character-bigram comparison for review, never proof of equivalence."""
    index = defaultdict(list)
    matches = []
    work = 0
    for location, raw in candidates:
        # Remove destinations to avoid grouping unrelated text with the same long URL.
        text = re.sub(r"\s+", "", MD_LINK.sub(" ", raw).casefold())
        if not 10 <= len(text) <= 1000:
            continue
        grams = set(zip(text, text[1:]))
        work += sum(len(index[g]) for g in grams)
        if work > 500000 or len(matches) >= 100:
            return matches, True
        overlap = Counter(pair for g in sorted(grams) for pair in index[g])
        numbers = re.findall(r"\d+(?:\.\d+)?%?", text)
        for (other, size, values), common in overlap.items():
            if other[0] == location[0] or (draft and draft not in (other[0], location[0])):
                continue
            score = 2 * common / (size + len(grams))
            if score >= 0.70:
                matches.append(dict(left=other, right=location, dice=round(score, 3),
                                    numbers_changed=values != tuple(numbers)))
                if len(matches) >= 100:
                    return matches, True
        pair = (location, len(grams), tuple(numbers))
        for gram in grams:
            index[gram].append(pair)
    return matches, False


def consolidation(project, args):
    """Check textual preservation. Do not infer whether a rewrite is semantically equivalent."""
    paths = args.source + ([args.draft] if args.draft else [])
    if len(paths) < 2 or len({p.casefold() for p in paths}) != len(paths):
        raise ValueError("请提供至少两个不同的原稿，或一份原稿和独立草稿")
    if any(not p.lower().endswith(".md") for p in paths):
        raise ValueError("原稿和整合稿仅支持 Markdown (.md)")
    texts = references(project, dict.fromkeys(paths + args.ref))
    if project.errors:
        return {"complete": False}
    units, links, original, headings = defaultdict(list), defaultdict(list), {}, {}
    for path in paths:
        count = 0
        for location, raw in markdown_units(path, texts[path]):
            count += 1
            # Preserve labels and literal text. Compare URLs by resolved target including fragments.
            parts, start = [], 0
            if location[-1] != "code":
                for match in inline_links(raw):
                    url = markdown_url(match[1])
                    dest = link_target(path, url)
                    suffix = url[len(re.split(r"[?#]", url, 1)[0]):]
                    key = ("local", dest, suffix) if dest else ("literal", url)
                    links[key].append(location)
                    parts.extend((raw[start:match.start(1)], key))
                    start = match.end(1)
            parts.append(raw[start:])
            key = tuple(parts)
            units[key].append(location)
            original.setdefault(key, raw)
            if location[-1] == "heading":
                headings[path, location[1]] = key
        if not count:
            raise ValueError(f"{path} 为空，请核实文档选择")

    def positions(locations):
        return [dict(path=p, line=a, end=b, section=s, kind=k) for p, a, b, s, k in locations]

    def split(locations):
        return ([loc for loc in locations if loc[0] != args.draft],
                [loc for loc in locations if loc[0] == args.draft])

    shared, unique_units, missing, added = [], [], [], []
    matched, candidates, context_changes = [], [], []
    for key, locations in units.items():
        source, draft = split(locations)
        if locations[0][-1] != "code" and not (draft and source):
            candidates.append((locations[0], original[key]))
        if not source:
            added.extend(positions(draft))
            continue
        if len({loc[0] for loc in source}) > 1:
            shared.append(positions(source))
        else:
            unique_units.extend(positions(source))
        if args.draft and not draft:
            missing.append(positions(source))
        if draft and source:
            matched.append(dict(source=positions(source), draft=positions(draft)))
            contexts = {headings.get((p, section)) for p, _, _, section, _ in draft}
            changed = [loc for loc in source if headings.get((loc[0], loc[3])) not in contexts]
            if changed:
                context_changes.append(dict(source=positions(changed), draft=positions(draft)))
    similar, limited = similar_units(candidates, args.draft)
    for pair in similar:
        for side in ("left", "right"):
            pair[side] = positions([pair[side]])[0]
    callers_by_source = {p: callers(p, {r: texts[r] for r in args.ref}) for p in args.source}
    source_links, lost, unresolved = 0, [], []
    for key, locations in links.items():
        source, draft = split(locations)
        if source:
            source_links += 1
            if args.draft and not draft:
                lost.append(positions(source))
        if draft and key[0] == "local" and key[1] != ".":
            try:
                status = project.inspect(key[1])
            except ValueError:
                status = "outside"
            if status not in ("file", "dir"):
                unresolved.append(dict(status=status, locations=positions(draft)))
    report = dict(complete=True, sources=args.source, draft=args.draft, shared=shared,
                  similar=similar, similarity_limited=limited,
                  unique=unique_units, source_links=source_links, possible_callers=callers_by_source)
    if args.draft:
        report.update(matched=matched, missing=missing, added=added, lost_links=lost, unresolved_links=unresolved,
                      context_changes=context_changes,
                      preserved=not (missing or context_changes or lost or unresolved or project.errors))
    return report


def after_move(project, previous):
    """Verify a pure relocation against the last pre-move verification, without granting a new baseline."""
    moves = previous.get("moves")
    before = previous.get("states")
    refs = previous.get("references")
    if (not isinstance(moves, list) or not moves or previous.get("pending") != len(moves)
            or not isinstance(previous.get("links"), list)
            or not isinstance(before, dict) or not isinstance(refs, dict)):
        raise ValueError("需要执行前整批复核通过的计划")
    mapping = {}
    for row in moves:
        src, dst = relative(row["from"]), relative(row["to"])
        if (row.get("conflicts") != [] or not re.fullmatch("[0-9a-f]{64}", row["sha256"])
                or before[src]["kind"] != "file" or before[dst]["kind"] != "missing"):
            raise ValueError("缺少有效迁移基线")
        mapping[src] = dst
    hashes = {}
    current = {p: mapping.get(p, p) for p in refs}
    texts = references(project, current.values(), hashes)
    changed = [p for old, p in current.items() if p in hashes and hashes[p] != refs[old]]
    results = []
    for row in moves:
        src, dst = row["from"], row["to"]
        old, new = project.inspect(src), project.inspect(dst)
        matched = new == "file" and digest(project.root / dst) == row["sha256"]
        results.append(dict(source=src, destination=dst, source_kind=old, destination_kind=new,
                            hash_matches=matched, possible_old_callers=callers(src, texts)))
    scope = set(mapping) | set(mapping.values()) | set(changed)
    broken = [dict(document=p, target=t) for p, t in broken_links(project, texts, scope)]
    retargeted = []
    for src, dst in mapping.items():
        if dst not in texts or not src.lower().endswith(".md") or hashes[dst] != refs[src]:
            continue
        for link in markdown_links(texts[dst]):
            old, new = link_target(src, link), link_target(dst, link)
            if old and mapping.get(old, old) != new:
                retargeted.append(dict(document=dst, before=old, after=new))
    actual = Counter(move_links(project, texts))
    expected = Counter((current[doc], mapping.get(path, path)) for doc, path in previous["links"])
    lost = [dict(document=doc, expected=path, count=n) for (doc, path), n in (expected - actual).items()]
    passed = (not project.errors and not broken and not retargeted and not lost
              and all(r["source_kind"] == "missing" and r["hash_matches"] for r in results))
    return dict(relocations=results, changed_references=changed, broken_links=broken,
                retargeted_links=retargeted, missing_references=lost, passed=passed)


def plan(project, args, previous):
    if args.after:
        if args.move or args.ref or args.verify:
            raise ValueError("--after 只接受执行前复核结果")
        return after_move(project, previous)
    if args.verify:
        if args.move or args.ref or not isinstance(previous.get("references"), dict):
            raise ValueError("复查使用原计划的路径与引用")
        old = previous.get("moves")
        if not isinstance(old, list) or not old or not all(isinstance(m, dict) for m in old):
            raise ValueError("计划不完整")
        pairs = [(relative(m["from"]), relative(m["to"])) for m in old]
        args.ref = [relative(r) for r in previous["references"]]
    else:
        if not args.move:
            raise ValueError("需提供 --move FROM TO 或 --verify -")
        pairs = [(relative(a), relative(b)) for a, b in args.move]
    hashes = {}
    texts = references(project, args.ref, hashes)
    sources = {src for src, _ in pairs}
    links = [(doc, path) for doc, path in move_links(project, texts)
             if path in sources or (doc in sources and not doc.lower().endswith(".json"))]
    paths = [p.casefold() for pair in pairs for p in pair]
    states = {p: {"kind": project.inspect(p)} for pair in pairs for p in pair}
    if args.verify:
        # Record the reviewed callers at the last pre-write check.
        for path in texts:
            states.setdefault(path, {"kind": "file"})
    project.versions(states)
    moves = []
    for i, (src, dst) in enumerate(pairs):
        src_state, dst_state = states[src], states[dst]
        reasons = []
        refs = callers(src, texts)
        row = {"from": src, "to": dst, "callers": refs,
               "reason": old[i]["reason"] if args.verify else args.reason,
               "git": [src_state.get("git"), dst_state.get("git")],
               "rollback": f"核对归属与执行后哈希，确认 {src} 空闲后逆移并还原本批引用",
               "verify": "核对 SHA-256、链接、导入及构建入口",
               "risk": "发布锁、动态加载、外部消费者及未列引用待核实"}
        if any(paths.count(p) > 1 or any(q.startswith(p + "/") or p.startswith(q + "/") for q in paths)
               for p in (src.casefold(), dst.casefold())):
            reasons.append("批次路径重叠或大小写冲突")
        if any(posixpath.basename(p).casefold() in {POLICY, "agents.md", "handoff.md"} for p in (src, dst)):
            reasons.append("治理文件需专门审查")
        if src_state["kind"] == "file":
            row["sha256"] = digest(project.root / src)
        else:
            reasons.append("源缺失、受保护或非普通文件")
        if not vacant(dst_state):
            reasons.append("目标冲突或不可用")
        if src_state.get("git", "  ") not in ("  ", "??"):
            reasons.append("源有工作区或索引状态，先核实归属")
        if "/" not in dst and matches(dst, project.policy.get("deny_root", [])):
            reasons.append("目标违反根目录规则")
        for pattern, dirs in misplaced(dst, project.policy):
            reasons.append(f"目标违反 only_in {pattern}，允许目录 " + "、".join(dirs))
        if src_state.get("tracked") and matches(dst, project.policy.get("deny_tracked", [])):
            reasons.append("目标禁止跟踪，需单独核实版本策略")
        if args.verify:
            prior = old[i]
            if prior.get("conflicts") or not prior.get("sha256"):
                reasons.append("原计划不可执行")
            elif src_state["kind"] == "missing" and dst_state["kind"] == "file":
                if digest(project.root / dst) == prior["sha256"]:
                    row.update(status="已在目标，核实归属和引用，不重复迁移", conflicts=[])
                    moves.append(row)
                    continue
            elif row.get("sha256") != prior["sha256"] or row["git"] != prior["git"]:
                reasons.append("源或 Git 状态变化")
            if hashes != previous["references"] or refs != prior["callers"]:
                reasons.append("引用文件变化")
        if project.errors:
            reasons.append("检查不完整")
        row.update(status="暂停" if reasons else "待人工核准", conflicts=reasons)
        moves.append(row)
    pending = sum(m["status"] == "待人工核准" for m in moves)
    result = {"moves": moves, "references": hashes, "pending": pending, "links": links}
    if args.verify and pending == len(moves) and not project.errors:
        result["states"] = states
    return result


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        if "--json" in sys.argv[1:]:
            print(json.dumps({"exit_code": 2, "errors": [message]}, ensure_ascii=False))
            self.exit(2)
        super().error(message)


def parser():
    cli = ArgumentParser(description="Repo Steward · 只读仓库检查 / read-only repository checks")
    cli.add_argument("--version", action="version", version=f"repo-steward {VERSION}")
    sub = cli.add_subparsers(dest="command", required=True)
    for name, label in [
        ("design", "Sketch a layout / 最小设计"),
        ("contract", "Review project rules / 核对项目指令"),
        ("place", "Choose a path / 写前选址"),
        ("snapshot", "Capture a baseline / 写前状态"),
        ("check", "Check task paths / 任务收尾"),
        ("audit", "Inspect a tree / 结构体检"),
        ("plan", "Preview a move / 迁移预览"),
        ("consolidate", "Compare documents / 比对文档和整合稿"),
    ]:
        p = sub.add_parser(name, help=label)
        p.add_argument("--root", required=True, help="项目根目录 / project root")
        p.add_argument("--json", action="store_true", help="Full JSON output / 输出完整 JSON")
        p.add_argument("--no-git", action="store_true", help="Skip Git, tracking unknown / 不调用 Git，跟踪状态未知")
        if name == "design":
            p.add_argument("--type", choices=["auto", *DESIGNS], default="auto")
            p.add_argument("--contract", action="store_true", help="Preview file placement rules / 预览可合并到项目说明的文件管理约定")
        if name == "contract":
            p.add_argument("--entry", type=relative, required=True, help="项目读取的公开指令文件 / instruction file")
            p.add_argument("--lang", choices=["en", "zh"], default="en", help="约定语言 / block language")
            p.add_argument("--check", action="store_true", help="约定缺失或不同步时退出 1 / require current block")
        if name == "place":
            p.add_argument("--snapshot", action="store_true", help="Include baseline if resolved / 同时记录唯一候选路径的写前状态")
            p.add_argument("--name", help="Filename, optional for summary and handoff / 文件名，summary 和 handoff 可省略")
            p.add_argument("--purpose", required=True, choices=LOCATIONS)
            p.add_argument("--module", help="Relative module directory / 模块相对目录")
            p.add_argument("--task", help="Task ID for temp or evidence / 临时或证据任务标识")
        if name in ("snapshot", "check"):
            p.add_argument("--path", action="append", type=relative,
                           help="相对文件路径，可重复 / repeat for each file")
        if name == "snapshot":
            p.add_argument("--new", action="append", type=relative,
                           help="写前检查拟新建文件，可重复 / preflight each proposed new file")
        if name == "consolidate":
            p.add_argument("--source", type=relative, action="append", required=True, help="Source Markdown, repeatable / 原始 Markdown，可重复")
            p.add_argument("--draft", type=relative, help="Separate draft / 待核对的独立整合稿")
        if name in ("audit", "check", "plan", "consolidate"):
            p.add_argument("--ref", action="append", type=relative, default=[], help="Reviewed text caller, repeatable / 公开文本引用方")
        if name == "check":
            p.add_argument("--staged", action="store_true", help="Check staged additions / 按当前项目规则检查索引新增路径")
            p.add_argument("--baseline", choices=["-"], help="Read baseline JSON from stdin / 读取 snapshot、带快照的选址或复核通过的计划 JSON")
        if name == "audit":
            p.add_argument("--parent-git", metavar="ROOT", help="Trusted parent checkout / 显式核对可信上级 Git 的项目子树")
            p.add_argument("--scope", choices=["auto", "project", "workspace"], default="auto")
            p.add_argument("--map", action="store_true", help="Include layout, matches and links / 目录概览、已声明文本的相同内容和文档链接")
        if name == "plan":
            p.add_argument("--move", nargs=2, action="append", metavar=("FROM", "TO"))
            p.add_argument("--reason", default="按指定映射预览，归属待核实")
            p.add_argument("--verify", choices=["-"], help="Recheck plan from stdin / 从标准输入读取原计划，复查变化")
            p.add_argument("--after", choices=["-"], help="Check move against verified plan from stdin / 从标准输入读取执行前复核结果，检查纯搬迁结果")
    return cli


def execute(args):
    if args.command == "snapshot" and not (args.new or args.path):
        raise ValueError("请传入 --new 或 --path")
    if args.command == "check" and not (args.staged or args.path):
        raise ValueError("请传入 --path 或 --staged")
    project = Project(args.root, args.no_git)
    cmd = args.command
    previous = {}
    header = dict(root=str(project.root), policy=project.policy, format=1, git_root=project.git)
    if cmd == "plan":
        header["plan_format"] = PLAN_FORMAT
    if getattr(args, "baseline", None) or getattr(args, "verify", None) or getattr(args, "after", None):
        previous = json.load(sys.stdin, object_pairs_hook=unique)
        expected = ("snapshot", "place", "plan") if cmd == "check" else ("plan",)
        if (isinstance(previous, dict) and previous.get("command") == "plan"
                and previous.get("plan_format") != PLAN_FORMAT):
            raise ValueError("迁移计划格式不兼容。搬迁前重新生成计划并复核，已搬迁时请对照原件核查引用")
        if (isinstance(previous, dict) and previous.get("root") == header["root"]
                and "policy" in previous and previous["policy"] != project.policy):
            raise ValueError("项目规则已变化。单独复核规则和已完成的改动，下一批写入前重新拍快照或重新生成计划")
        if (not isinstance(previous, dict) or previous.get("command") not in expected
                or any(previous.get(k) != v for k, v in header.items()) or previous.get("errors") != []):
            raise ValueError("基线不完整、项目不同或 Git 模式变化")
        if cmd == "check" and (previous["command"] != "snapshot" or "new" in previous):
            states = previous.get("states")
            if not isinstance(states, dict) or not states or previous.get("conflicts"):
                raise ValueError("缺少可复用快照，请检查写前冲突或迁移复核结果")
            if not set(args.path).issubset(states):
                raise ValueError("路径超出写前检查范围，额外文件请单独检查")
    if cmd == "place":
        body = place(project, args)
        if args.snapshot and body.get("kind") in ("missing", "file") and args.purpose != "evidence":
            path = body["path"]
            if body.get("configured_path", path) == path and not body.get("only_in") and not (
                    "/" not in path and matches(path, project.policy.get("deny_root", []))):
                states = {path: {"kind": body["kind"]}}
                project.versions(states)
                if body["kind"] == "missing" and not vacant(states[path]):
                    body["action"] = "目标存在 Git 状态，先核实删除或跟踪情况"
                elif not project.errors:
                    body["states"] = states
    elif cmd == "consolidate":
        body = consolidation(project, args)
    elif cmd == "contract":
        body = inspect_contract(project, args)
    elif cmd == "design":
        body = design(project, args.type)
        if args.contract:
            body["contract_draft"] = contract(project, body)
    elif cmd == "plan":
        body = plan(project, args, previous)
    else:
        body = review(project, args, previous)
    proposed = []
    if cmd == "snapshot" and args.new:
        proposed = args.new
    elif cmd == "place" and body.get("kind") == "missing":
        proposed = [body["path"]]
    elif cmd == "plan" and not args.after:
        proposed = [row["to"] for row in body["moves"]]
    elif cmd == "check":
        proposed = [p for p, s in body["states"].items() if s["kind"] == "file"]
    if warnings := depth_advice(proposed, project.policy):
        body["depth_advice"] = warnings
    blocked = bool(body.get("conflicts")) or any(item["block"] for item in body.get("findings", []))
    if cmd == "contract":
        blocked = body["status"] == "invalid" or (args.check and body["status"] != "current")
    if cmd == "plan" and args.after:
        blocked = not body["passed"]
    if cmd == "consolidate" and args.draft:
        blocked = not body.get("preserved")
    code = 3 if project.errors else int(blocked)
    return dict(**header, command=cmd, **body,
                skipped=project.skips, errors=project.errors, exit_code=code)


def display(out):
    if out.get("command") == "consolidate" and out["complete"]:
        print("跨文档相同组", len(out["shared"]), "独有位置", len(out["unique"]), "来源链接", out["source_links"])
        print("措辞相近", len(out["similar"]), "仅展示部分候选" if out["similarity_limited"] else "")
        for path, refs in out["possible_callers"].items():
            print(path, "可能引用方", refs)
        if out["draft"]:
            print("待核实原文", len(out["missing"]), "新增位置", len(out["added"]),
                  "章节变化", len(out["context_changes"]), "未保留链接", len(out["lost_links"]),
                  "未解析链接", len(out["unresolved_links"]))
        rows = out["missing"] if out["draft"] else [[loc] for loc in out["unique"][:8]]
        for row in rows[:8]:
            print(row[0]["path"], "行", row[0]["line"], "章节起始行", row[0]["section"])
        print("仅核对文本和简单链接，需人工复核语义、上下文和来源。完整位置见 --json")
        return
    if out.get("command") == "contract":
        print(out["entry"], out["status"])
        if "block" in out:
            print(out["block"])
        for error in out["errors"]:
            print(error)
        return
    if out.get("scope") == "staged":
        print("检查全部暂存新增路径，使用工作区规则，不推断改动归属")
    if "contract_draft" in out:
        print("项目文件约定草案 · 仅预览，核实实际入口和例外后再合并")
        for line in out["contract_draft"]:
            print("-", line)
        for error in out["errors"]:
            print(error)
        return
    if "findings" in out:
        if out.get("depth_advice"):
            print("主干目录深度建议复核", out["depth_advice"])
        if out.get("parent_coverage"):
            coverage = out["parent_coverage"]
            print("上级 Git 项目子树，索引", coverage["indexed"], "可见已跟踪", coverage["tracked_visible"],
                  "旧址缺失", len(coverage["missing"]), "未跟踪", len(coverage["untracked"]),
                  "忽略", len(coverage["ignored"]))
        print(f"检查 {out['inspected']} 项，发现 {len(out['findings'])} 条，引用文本 {len(out['references'])} 份")
        if "map" in out:
            layout = out["map"]
            if "entries" in layout:
                shape = layout["structure"]
                print("交接文件", shape["handoffs"], "主干最深", shape["deepest"], "复核阈值", shape["limit"])
                for folder, depth in list(shape["deep_directories"].items())[:5]:
                    print("主干较深", depth, folder)
                for group in shape["document_clusters"][:8]:
                    print("文档集中，核对是否需要整合", group["directory"], group["count"], "份，短文档", len(group["small"]))
                if shape["tiny_documents"]:
                    print("极短文档待核实", shape["tiny_documents"][:8])
                entries = layout["entries"]
                print("根级 README", entries["readmes"], "项目指令", entries["instructions"],
                      "编号文档", len(entries["numbered_notes"]), "机器规则", entries["policy"])
                pubs = layout["publications"]
                print("独立入口同名线索", len(layout["separate_entries"]), "Markdown/PDF 同名配对",
                      len(layout["markdown_pdf_pairs"]), "静态检查跳过", len(pubs["skipped"]))
                for main, info in pubs["manuscripts"].items():
                    print(main, "输入", len(info["inputs"]), "引用键", info["citation_count"],
                          "未覆盖", len(info["incomplete"]), "未解析键",
                          "未核对" if info["unresolved"] is None else len(info["unresolved"]))
                for issue in pubs["issues"][:5]:
                    print(issue["rule"], issue["path"], issue.get("line", ""), "→", issue["target"])
            for area, row in layout["areas"].items():
                print(area, "可见文件", row["files"], "位置配置", row["configured"], "名称线索", row["hints"])
            for paths in layout["identical"]:
                print("所选文本字节相同，分别核实使用方", "、".join(paths))
            for doc, targets in layout["links"].items():
                if targets:
                    print(doc, "链接到", "、".join(targets))
        for rule in out["top"]:
            row = next(f for f in out["findings"] if f["rule"] == rule)
            paths = out["groups"][rule]
            print(f"[{row['level']} · {row['source']}] {rule}（{len(paths)}） {'、'.join(paths[:5])}")
            print(f"  {row['impact']}。{row['advice']}")
        for item in out["findings"]:
            if item["block"]:
                print("阻断", item["path"], item["rule"])
        for path, refs in out["referenced_root"].items():
            print("根文件原位核实", path, "可能引用方", "、".join(refs))
        if out["ignored_outputs"]:
            print("同名和版本副本检查排除 Git 忽略的产物", out["ignored_outputs"], "项")
        for key in ("boundaries", "registered", "unknown", "outside_task"):
            if out.get(key):
                print(key, "、".join(out[key][:10]))
        if out.get("skipped"):
            print("保护或跳过", len(out["skipped"]), list(out["skipped"].items())[:5])
        if out.get("baseline") is False:
            print("无基线，无法确定是否新增")
        if out.get("scope") == "workspace":
            print("工作空间仅检查顶层和登记，不查询 Git")
        elif not out["git_root"] and not out.get("parent_coverage"):
            print("未使用 Git，跟踪状态未知")
        for error in out["errors"]:
            print(error)
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))


def main():
    # Pipes on Windows otherwise use the active code page, losing non-ASCII paths.
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = parser().parse_args()
    try:
        out = execute(args)
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        reason = str(exc) if type(exc) is ValueError else "无效规则、路径或输入"
        out = {"exit_code": 2, "errors": [reason]}
    except OSError:
        out = {"exit_code": 3, "errors": ["无法访问项目或文件，扫描不完整"]}
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        display(out)
    return out["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
