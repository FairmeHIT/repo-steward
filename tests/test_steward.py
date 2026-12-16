"""Exercise the real CLI against disposable project roots only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/repo_steward.py"


class Steward(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / ".tmp"
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.root.mkdir()

    def write(self, path, text="example"):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    def call(self, command, *args, data=None, code=0):
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", CLI, command,
             "--root", self.root, "--json", *args],
            input=json.dumps(data), encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def policy(self):
        self.write(".repo-steward.json", (ROOT / "assets/policy-template.json").read_text())

    def inventory(self):
        return {p.relative_to(self.root): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def test_empty(self):
        self.assertEqual(list(self.call("design")["tree"]), ["<entry>"])
        self.assertEqual(self.call("audit")["findings"], [])
        self.assertEqual(self.inventory(), {})

    def test_generalization_design_uses_local_evidence(self):
        self.write("docs/guide.md")
        self.write("lib/parse.py")
        self.write("test/test_parse.py")
        report = self.call("design")
        self.assertEqual(report["type"], "software")
        self.assertEqual(set(report["tree"]), {"lib/", "test/"})
        self.assertEqual({s["type"] for s in report["signals"]}, {"software", "docs"})
        self.assertEqual(self.call("design", "--type", "docs")["type"], "docs")

    def test_generalization_alternatives_respect_policy_and_module(self):
        self.write("modules/core/app/view.ts")
        self.write("modules/core/lib/parse.ts")
        self.write("src/main.ts")
        args = ("place", "--purpose", "source", "--module", "modules/core",
                "--name", "extra.ts", "--snapshot")
        result = self.call(*args)
        self.assertEqual(result["kind"], "ambiguous")
        self.assertEqual(set(result["candidates"]), {"modules/core/app/extra.ts", "modules/core/lib/extra.ts"})
        self.assertNotIn("states", result)
        self.write(".repo-steward.json", '{"version":1,"only_in":{"extra.ts":["modules/core/lib/"]}}')
        self.assertEqual(self.call(*args)["path"], "modules/core/lib/extra.ts")
        self.write(".repo-steward.json", '{"version":1,"locations":{"source":"app"}}')
        self.assertEqual(self.call(*args)["path"], "modules/core/app/extra.ts")

    def test_generalization_detects_parallel_ownership(self):
        self.write("app/screen.ts")
        self.write("lib/parse.ts")
        self.write("package.json", "{}")
        layout = self.call("design")
        self.assertEqual(set(layout["alternatives"]["source"]), {"app", "lib"})
        self.assertNotIn("lib/", layout["tree"])
        reuse = self.call("place", "--purpose", "source", "--name", "screen.ts")
        self.assertEqual(reuse["path"], "app/screen.ts")

    def test_generalization_unfamiliar_layout_withholds_default_snapshot(self):
        self.write("components/payments/checks/test_amount.py")
        self.write("site/content/intro.md")
        before = self.inventory()
        for role, name in (("test", "test_new.py"), ("source", "new.py"), ("doc", "new.md"),
                           ("tool", "lint.py"), ("asset", "plot.svg")):
            with self.subTest(role=role):
                result = self.call("place", "--purpose", role, "--name", name, "--snapshot")
                self.assertEqual((result["kind"], result["basis"]), ("ambiguous", "fallback"))
                self.assertNotIn("path", result)
                self.assertNotIn("states", result)
        self.assertEqual(self.inventory(), before)

    def test_generalization_module_evidence_is_local(self):
        args = ("place", "--purpose", "test", "--name", "test_tax.py", "--snapshot")
        self.write("tests/end_to_end.py")
        self.assertEqual(self.call(*args)["basis"], "directory")
        scoped = (*args, "--module", "packages/billing")
        self.assertNotIn("states", self.call(*scoped))
        self.write("packages/billing/checks/test_totals.py")
        self.assertEqual(self.call(*scoped)["kind"], "ambiguous")
        self.write(".repo-steward.json", '{"version":1,"locations":{"test":"checks"}}')
        placed = self.call(*scoped)
        self.assertEqual(placed["basis"], "configured")
        self.assertIn("packages/billing/checks/test_tax.py", placed["states"])

    def test_generalization_rule_and_existing_file_precede_fallback(self):
        args = ("place", "--purpose", "test", "--name", "test_io.py", "--snapshot")
        self.write(".repo-steward.json", '{"version":1,"only_in":{"test_*.py":["tests/"]}}')
        self.assertEqual(self.call(*args)["basis"], "only_in")
        self.write("test_io.py")
        self.write(".repo-steward.json", '{"version":1,"locations":{"test":"checks"}}')
        result = self.call(*args)
        self.assertEqual(result["basis"], "existing")
        self.assertEqual(result["path"], "test_io.py")
        self.assertNotIn("states", result)

    def test_generalization_uses_only_real_markers(self):
        self.write("src")
        self.write("docs/index.md")
        self.write("Cargo.toml/note.txt")
        self.assertEqual(self.call("design")["type"], "docs")
        self.write("go.mod")
        self.assertEqual(self.call("design")["type"], "software")

    def test_generalization_no_guessed_script_or_runtime(self):
        self.write("alpha.py")
        self.write("beta.py")
        self.write("private.py")
        design = self.call("design")
        self.assertEqual(design["alternatives"]["entry"], ["alpha.py", "beta.py"])
        self.assertEqual(list(design["tree"]), ["<entry>"])
        self.write("script/pack.sh")
        self.assertEqual(self.call("place", "--purpose", "tool", "--name", "lint.sh")["path"], "script/lint.sh")

    def test_generalization_probes_require_evidence(self):
        self.write("src/main.py")
        self.write("probes/p.py")
        self.assertEqual(self.call("design")["type"], "software")
        self.write("evidence/latest/record.json")
        result = self.call("design")
        self.assertEqual(result["type"], "eval")
        self.assertEqual(set(result["tree"]), {"probes/", "evidence/"})

    def test_standalone_skill_root(self):
        self.write("SKILL.md")
        self.write("docs/HANDOFF.md")
        result = self.call("design")
        self.assertEqual(result["type"], "agent")
        self.assertEqual(list(result["tree"]), ["SKILL.md"])

    def test_placement(self):
        def place(role, *args):
            return self.call("place", "--name", "probe.py", "--purpose", role, *args)
        self.assertEqual(place("temp", "--task", "io")["path"], ".tmp/io/probe.py")
        self.assertEqual(place("tool")["path"], "tools/probe.py")
        self.write("packages/api/test/mock.js")
        self.assertEqual(place("test", "--module", "packages/api")["path"], "packages/api/test/probe.py")
        self.write("scripts/probe.py")
        self.assertEqual(place("tool")["kind"], "file")
        self.write("package.json")
        self.write("pnpm-lock.yaml")
        self.write("pyproject.toml")
        self.assertEqual(self.call("audit")["findings"], [])
        self.assertEqual(self.call("design")["type"], "monorepo")

    def test_contract_respects_local_layout_and_does_not_write(self):
        self.write(".agents/skills/formatter/SKILL.md")
        self.write("package.json", "{}")
        self.write("lib/module.js")
        self.write("test/module.js")
        self.write(".repo-steward.json", '{"version":1,"locations":{"temp":"scratch"}}')
        initial = self.inventory()
        result = self.call("design", "--contract")
        self.assertEqual(result["type"], "software")
        self.assertEqual(set(result["tree"]), {"lib/", "test/"})
        self.assertIn("scratch/<task>/", str(result["contract_draft"]))
        self.assertEqual(self.call("design", "--contract"), result)
        self.assertEqual(initial, self.inventory())

    def test_instruction_block_roundtrip_and_read_only(self):
        args = ("contract", "--entry", "AGENTS.md")
        draft = self.call(*args)
        self.assertEqual(draft["status"], "missing")
        self.call(*args, "--check", code=1)
        self.assertEqual(self.inventory(), {})
        entry = self.write("AGENTS.md", "Local rules about repo-steward: keep these.")
        preview = self.call(*args)
        self.assertEqual(preview["status"], "absent")
        self.assertEqual(preview["block"], draft["block"])
        self.assertNotIn("Local rules", json.dumps(preview))
        block = draft["block"].replace("\n", "\r\n")
        entry.write_bytes(("\ufeffLocal rules\r\n" + block + "\r\nOther instructions").encode())
        initial = self.inventory()
        self.assertEqual(self.call(*args, "--check")["status"], "current")
        self.assertNotIn("block", self.call(*args))
        self.assertEqual(self.inventory(), initial)

    def test_instruction_policy_change_and_refresh(self):
        args = ("contract", "--entry", "guide/team.md", "--lang", "zh")
        entry = self.write("guide/team.md", self.call(*args)["block"])
        rule = {"version": 1, "locations": {"temp": "workbench"}}
        policy = self.write(".repo-steward.json", json.dumps(rule))
        self.assertEqual(self.call(*args, "--check", code=1)["status"], "drift")
        block = self.call(*args)["block"]
        self.assertNotIn("workbench", block)
        entry.write_bytes(block.encode())
        policy.write_text(json.dumps(dict(reversed(list(rule.items()))), indent=4))
        self.assertEqual(self.call(*args, "--check")["status"], "current")
        rule["locations"]["temp"] = "scratch"
        policy.write_text(json.dumps(rule))
        self.assertEqual(self.call(*args, "--check", code=1)["status"], "drift")
        entry.write_bytes(self.call(*args)["block"].encode())
        self.assertEqual(self.call(*args, "--check")["status"], "current")
        policy.unlink()
        self.call(*args, "--check", code=1)

    def test_instruction_language_and_manual_changes(self):
        args = ("contract", "--entry", "guide.md")
        block = self.call(*args)["block"]
        self.write("guide.md", block)
        other = self.call(*args, "--lang", "zh")
        self.assertEqual(other["status"], "drift")
        self.assertNotEqual(other["block"], block)
        self.write("guide.md", block.replace(".tmp/", "unused/"))
        self.assertEqual(self.call(*args, "--check", code=1)["status"], "drift")
        self.assertEqual(self.call(*args)["block"], block)

    def test_instruction_duplicate_or_broken_markers(self):
        args = ("contract", "--entry", "GUIDE.md")
        block = self.call(*args)["block"]
        lines = block.splitlines()
        for text in [block + "\n" + block, lines[0], lines[-1], lines[-1] + "\n" + lines[0],
                     "  " + block, block + " unexpected"]:
            self.write("GUIDE.md", text)
            result = self.call(*args, code=1)
            self.assertEqual(result["status"], "invalid")
            self.assertNotIn("block", result)

    def test_instruction_unreadable_entry_never_suggests_writing(self):
        self.policy()
        self.write("notes.md").write_bytes(b"\xff")
        self.write("nested/.git/index")
        for entry in ["notes.md", "nested/guide.md", ".env", "archive/guide.md", "notes.md/child"]:
            result = self.call("contract", "--entry", entry, "--check", code=3)
            self.assertEqual(result["status"], "unreadable")
            self.assertNotIn("block", result)
        self.call("contract", "--entry", ".repo-steward.json", code=2)
        self.call("contract", "--entry", "../outside", code=2)

    def test_placement_rule_across_lifecycle(self):
        self.write(".repo-steward.json", json.dumps({
            "version": 1, "only_in": {"test_*.py": ["tests/", "packages/api/test"]}}))
        self.write("old/test_old.py")
        self.write("packages/api/test/existing.py")
        suggestion = self.call("place", "--module", "packages/api", "--name", "test_a.py",
                               "--purpose", "test")
        self.assertEqual(suggestion["path"], "packages/api/test/test_a.py")
        self.assertNotIn("only_in", suggestion)
        wrong = self.call("place", "--purpose", "tool", "--name", "test_a.py")
        self.assertIn("only_in", wrong)
        paths = ["old/test_old.py", "packages/api/test/test_a.py", "tests/unit/test_b.py",
                 "tests_extra/test_c.py", "test_d.py"]
        flags = [item for path in paths for item in ("--path", path)]
        before = self.call("snapshot", *flags)
        for path in paths[1:]:
            self.write(path)
        current = self.call("check", *flags, "--baseline", "-", data=before, code=1)
        self.assertEqual({f["path"] for f in current["findings"] if f["block"]}, set(paths[-2:]))
        self.assertFalse(any(f["block"] for f in self.call("check", *flags)["findings"]))
        self.assertEqual(len(self.call("audit")["groups"]["only_in test_*.py"]), 3)
        self.assertEqual(self.call("plan", "--move", paths[0], "src/test_old.py")["pending"], 0)
        self.assertEqual(self.call("plan", "--move", paths[0], "tests/test_old.py")["pending"], 1)

    def test_invalid_routes(self):
        for rule in ([], {"test.py": []}, {"*/x.py": ["tests"]}, {"*": ["../folder"]},
                     {"*.py": [""]}, {"*": "src"}, {"*.py": [None]}):
            self.write(".repo-steward.json", json.dumps({"version": 1, "only_in": rule}))
            self.call("audit", code=2)

    def test_policy_change_requires_new_baseline(self):
        flags = ("--path", "new.log")
        old = self.call("snapshot", *flags)
        self.policy()
        changed = self.call("check", *flags, "--baseline", "-", data=old, code=2)
        self.assertTrue(changed["errors"])
        fresh = self.call("snapshot", *flags)
        self.write("new.log")
        self.call("check", *flags, "--baseline", "-", data=fresh, code=1)

    def test_staged_requires_git_and_separate_scope(self):
        self.call("check", "--staged", code=3)
        self.call("check", "--staged", "--path", "x", code=2)
        self.call("check", "--staged", "--no-git", code=2)
        self.call("check", code=2)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_staged_catches_unreported_files_and_rename(self):
        self.git("init", "-q")
        self.write("old.log")
        self.write("tools/probe.py")
        self.git("add", "--", "old.log", "tools/probe.py")
        self.assertEqual(self.call("check", "--staged")["inspected"], 2)
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        self.policy()
        self.write("old.log", "changed")
        self.write("unreported.log")
        self.write("parallel.log")
        self.write(".env", "MUST_NOT_APPEAR")
        self.git("mv", "tools/probe.py", "probe.py")
        self.git("add", "-f", "--", "old.log", "unreported.log", ".env")
        (self.root / "unreported.log").unlink()
        before = self.inventory()
        result = self.call("check", "--staged", code=1)
        self.assertEqual({f["path"] for f in result["findings"] if f["block"]},
                         {"unreported.log", ".env", "probe.py"})
        self.assertEqual(result["inspected"], 3)
        self.assertNotIn("MUST_NOT_APPEAR", str(result))
        self.assertEqual(before, self.inventory())

    def test_baseline(self):
        self.policy()
        self.write("old.log")
        paths = ["--path", "old.log", "--path", "probe.py"]
        before = self.call("snapshot", *paths, "--path", "parallel.log")
        self.write("parallel.log")
        self.write("probe.py")
        result = self.call("check", *paths, "--baseline", "-", data=before, code=1)
        self.assertFalse(result["git_root"])
        self.assertEqual(result["outside_task"], ["parallel.log"])
        self.assertEqual([f["path"] for f in result["findings"] if f["block"]], ["probe.py"])
        self.assertEqual(self.call("check", *paths)["unknown"], ["old.log", "probe.py"])
        before["root"] += "2"
        self.call("check", *paths, "--baseline", "-", data=before, code=2)

    def test_preflight_mixed_batch_is_read_only_and_reusable(self):
        self.policy()
        self.write("legacy.log")
        initial = self.inventory()
        paths = ["legacy.log", "packages/api/test/test_产品.py", ".tmp/io/trace.log"]
        before = self.call("snapshot", "--path", paths[0], "--new", paths[1], "--new", paths[2])
        self.assertEqual(self.inventory(), initial)
        self.assertEqual(before["conflicts"], {})
        self.assertEqual(before["local_only"], {paths[2]: ".tmp/"})
        self.assertEqual(set(before["states"]), set(paths))
        self.write(paths[1])
        check = ("check", "--baseline", "-", "--path", paths[0], "--path", paths[1])
        result = self.call(*check, data=before)
        self.assertEqual(result["outside_task"], [paths[2]])
        self.assertEqual(result["states"][paths[1]]["origin"], "新增")
        self.assertFalse(any(row["block"] for row in result["findings"]))
        self.call(*check, "--path", "extra.py", data=before, code=2)

    def test_generalization_successive_tasks_reuse_handoff_and_keep_probes_local(self):
        self.policy()
        self.write("docs/other.md", "another editor")
        paths = ["HANDOFF.md", "packages/api/test/test_price.py"]
        for n in range(3):
            with self.subTest(round=n):
                denied = self.call("snapshot", "--new", "probe.py", "--new", "test_price.py", code=1)
                self.assertEqual(set(denied["conflicts"]), {"probe.py", "test_price.py"})
                probe = self.call("place", "--purpose", "temp", "--task", f"r{n}", "--name", "probe.py")
                self.assertEqual(probe["path"], f".tmp/r{n}/probe.py")
                handoff = self.call("place", "--purpose", "handoff")
                self.assertEqual(handoff["path"], paths[0])
                self.assertEqual(handoff["kind"], "file" if n else "missing")
                flag = "--path" if n else "--new"
                before = self.call("snapshot", flag, paths[0], flag, paths[1], "--new", probe["path"])
                self.assertEqual(before["local_only"], {probe["path"]: ".tmp/"})
                for p in paths + [probe["path"]]:
                    self.write(p, f"round {n}")
                flags = [v for p in paths + [probe["path"]] for v in ("--path", p)]
                self.call("check", *flags, "--baseline", "-", data=before)
        shape = self.call("audit", "--map")["map"]["structure"]
        self.assertEqual(shape["handoffs"], ["HANDOFF.md"])
        self.assertEqual((self.root / "docs/other.md").read_text(), "another editor")

    def test_preflight_collects_conflicts_without_partial_baseline(self):
        self.policy()
        self.write("tools/used.py")
        initial = self.inventory()
        paths = ["probe.py", "src/test_net.py", "tools/used.py", "archive/a", "runs/R1/out", ".env"]
        flags = [arg for path in paths for arg in ("--new", path)]
        failed = self.call("snapshot", "--new", "tests/test_net.py", *flags, code=1)
        self.assertEqual(set(failed["conflicts"]), set(paths))
        self.assertIn("deny_root probe.py", failed["conflicts"]["probe.py"])
        self.assertIn("packages/api/test/", str(failed["conflicts"]["src/test_net.py"]))
        self.assertNotIn("states", failed)
        self.call("check", "--path", "tests/test_net.py", "--baseline", "-", data=failed, code=2)
        self.assertEqual(self.inventory(), initial)

    def test_preflight_checks_implicit_parent_directories(self):
        for a, b in [("src/a.py", "src/A.py"), ("Test/a", "test/b"), ("src/a/b", "src/a")]:
            with self.subTest(a=a, b=b):
                failed = self.call("snapshot", "--new", a, "--new", b, code=1)
                self.assertTrue(failed["conflicts"])
        self.call("snapshot", "--path", "existing", "--new", "existing/nested", code=1)
        self.call("snapshot", "--new", "src/a", "--new", "src/b")

    def test_preflight_requires_unambiguous_paths(self):
        self.call("snapshot", code=2)
        self.call("snapshot", "--new", "../x", code=2)
        self.call("snapshot", "--new", "a/b", "--path", r"a\b", code=2)
        self.call("snapshot", "--new", "a", "--new", "a", code=2)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_preflight_respects_deleted_git_files_and_local_only(self):
        self.git("init", "-q")
        self.policy()
        path = "tools/old.py"
        file = self.write(path)
        self.git("add", "--", path)
        self.git("-c", "user.name=Tester", "-c", "user.email=a@example.com", "commit", "-m", "seed")
        file.unlink()
        for staged in (False, True):
            if staged:
                self.git("add", "-u", "--", path)
            self.call("snapshot", "--new", path, code=1)
            placed = self.call("place", "--name", "old.py", "--purpose", "tool", "--snapshot")
            self.assertNotIn("states", placed)
        log = ".tmp/io/trace.log"
        before = self.call("snapshot", "--new", log)
        self.write(log)
        self.call("check", "--path", log, "--baseline", "-", data=before)
        self.git("add", "-f", "--", log)
        self.call("check", "--path", log, "--baseline", "-", data=before, code=1)

    def test_place_with_snapshot(self):
        args = ("place", "--name", "test_io.py", "--purpose", "test")
        before = self.call(*args, "--snapshot")
        self.assertEqual(before["basis"], "empty")
        self.assertEqual(before["path"], "tests/test_io.py")
        self.assertEqual(before["states"][before["path"]]["kind"], "missing")
        self.write(before["path"])
        check = ("check", "--baseline", "-", "--path", before["path"])
        self.assertEqual(self.call(*check, data=before)["states"][before["path"]]["origin"], "新增")
        self.call(*check, "--path", "other.py", data=before, code=2)
        self.call(*check, data=self.call(*args), code=2)
        self.write("test/test_io.py")
        self.assertNotIn("states", self.call(*args, "--snapshot"))

    def test_no_snapshot_for_blocked_placement(self):
        self.policy()
        for name, role in [("probe.py", "entry"), ("test_x.py", "tool"),
                           (".env", "source"), ("r.json", "evidence")]:
            result = self.call("place", "--name", name, "--purpose", role, "--task", "r1", "--snapshot")
            self.assertNotIn("states", result)

    def test_verified_plan_baseline(self):
        source = self.write("old.md")
        self.write("README.md", "[link](old.md)")
        move = self.call("plan", "--move", "old.md", "new.md", "--ref", "README.md")
        check = ("check", "--baseline", "-", "--path", "old.md", "--path", "new.md",
                 "--path", "README.md", "--ref", "README.md")
        self.call(*check, data=move, code=2)
        verified = self.call("plan", "--verify", "-", data=move)
        source.rename(self.root / "new.md")
        result = self.call(*check, data=verified)
        self.assertEqual(result["states"]["new.md"]["origin"], "新增")
        self.assertEqual(result["unknown"], [])
        self.assertIn("旧址引用", result["groups"])
        self.write("README.md", "[link](new.md)")
        self.assertEqual(self.call(*check, data=verified)["findings"], [])
        self.assertNotIn("states", self.call("plan", "--verify", "-", data=move))

    def test_changed_source_cannot_supply_baseline(self):
        self.write("old.md")
        move = self.call("plan", "--move", "old.md", "new.md")
        self.write("old.md", "concurrent update")
        failed = self.call("plan", "--verify", "-", data=move)
        self.assertNotIn("states", failed)
        self.call("check", "--path", "new.md", "--baseline", "-", data=failed, code=2)

    def test_existing_files_with_project_defaults(self):
        self.policy()
        self.write("packages/api/test/test_io.py")
        suggestion = self.call("place", "--purpose", "test", "--module", "packages/api",
                               "--name", "test_io.py")
        self.assertEqual(suggestion["kind"], "file")
        self.assertEqual(suggestion["path"], "packages/api/test/test_io.py")
        self.assertEqual(suggestion["configured_path"], "packages/api/tests/test_io.py")
        self.write("packages/api/tests/test_io.py")
        ambiguous = self.call("place", "--purpose", "test", "--module", "packages/api",
                              "--name", "test_io.py")
        self.assertEqual(ambiguous["kind"], "ambiguous")
        self.assertEqual(len(ambiguous["existing"]), 2)

    def test_after_moving_same_filename(self):
        source = self.write("guide.md")
        self.write("README.md", "[guide.md](guide.md#install)")
        flags = ("--path", "guide.md", "--path", "docs/guide.md")
        before = self.call("snapshot", *flags)
        (self.root / "docs").mkdir()
        source.rename(self.root / "docs/guide.md")
        def review():
            return self.call("check", *flags, "--ref", "README.md", "--baseline", "-", data=before)
        self.assertIn("旧址引用", review()["groups"])
        self.write("README.md", "[guide.md](./docs/guide.md#install)")
        self.assertEqual(review()["findings"], [])
        self.write("docs/index.md", "[link](../%67uide.md)")
        result = self.call("check", *flags, "--ref", "docs/index.md", "--baseline", "-", data=before)
        self.assertIn("旧址引用", result["groups"])

    def test_read_only_reference_does_not_expand_scope(self):
        self.write("README.md", "[historic](old/topic.md) [guide](guide.md)")
        self.write("guide.md")
        self.write("packages/stats/metrics.py")
        flags = ("--path", "packages/stats/metrics.py", "--ref", "README.md")
        check = self.call("check", *flags)
        self.assertEqual(check["inspected"], 1)
        self.assertEqual(check["findings"], [])
        self.assertIn("相对链接", self.call("audit", "--ref", "README.md")["groups"])

    def test_bad_policy(self):
        for invalid in ['{"version":1,"deny_rot":[]}', '{"version":1,"version":1}',
                        '{"version":1,"locations":{"tool":"../a"}}', "[]", "{"]:
            self.write(".repo-steward.json", invalid)
            self.call("audit", code=2)

    def test_boundaries(self):
        for name in [".env", "runs/001/x.log", "private/config", "models/a", "vendor/app",
                     "embedded/.git/config", "archive/old", "dataset/a", "secret.key", "db.sqlite"]:
            self.write(name, "NEVER_OUTPUT")
        self.policy()
        report = self.call("audit")
        self.assertEqual(len(report["skipped"]), 10)
        self.assertNotIn("NEVER_OUTPUT", str(report))
        self.call("audit", "--ref", ".env", code=3)
        for src in ["runs/001/x.log", ".env", "embedded/file", "archive/old"]:
            self.assertEqual(self.call("plan", "--move", src, "docs/file")["pending"], 0)
        for path in ["../file", "c:/x", "/abs", r"..\file", "a:stream", "CON", "x./test"]:
            self.call("plan", "--move", path, "ok", code=2)

    def test_link(self):
        target = self.root.parent / "outside"
        target.mkdir()
        (target / "debug.py").write_text("outside")
        link = self.root / "alias"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
            self.addCleanup(os.rmdir, link)
        else:
            link.symlink_to(target, target_is_directory=True)
            self.addCleanup(link.unlink)
        self.assertIn("alias", self.call("audit")["skipped"])
        self.assertEqual(self.call("plan", "--move", "alias/debug.py", "file")["pending"], 0)
        self.call("audit", "--root", link, code=2)

    def test_governance_at_any_depth(self):
        for name in ("api/AGENTS.md", "api/agents.md", "app/.repo-steward.json"):
            self.write(name)
            result = self.call("plan", "--move", name, "docs/rules.md")
            self.assertEqual(result["pending"], 0)

    def test_unicode_pipe(self):
        self.write("指南.md")
        cmd = [sys.executable, "-S", "-B", CLI]
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        args = ["--root", self.root, "--path", "指南.md", "--json"]
        raw = subprocess.check_output([*cmd, "snapshot", *args], env=env, timeout=30)
        result = subprocess.check_output([*cmd, "check", *args, "--baseline", "-"],
                                         input=raw, env=env, timeout=30)
        self.assertEqual(json.loads(result)["states"]["指南.md"]["origin"], "已有")

    def test_hardlink_and_protected_destination(self):
        source = self.write("notes.md")
        os.link(source, self.root / "copy.md")
        report = self.call("audit")
        self.assertIn("copy.md", report["skipped"])
        self.write("guide.md")
        self.assertEqual(self.call("plan", "--move", "guide.md", "runs/guide.md")["pending"], 0)

    def test_portable_paths(self):
        for path in ("con.txt", "LPT1.txt", "COM¹.log", "test/NUL", "foo/../../notes"):
            self.call("check", "--path", path, code=2)

    def test_workspace(self):
        self.write("project/src/debug.py")
        self.write(".workspace/projects.json", '{"projects":[{"path":"project"}]}')
        report = self.call("audit", "--scope", "workspace")
        self.assertEqual(report, self.call("audit"))
        self.assertEqual(report["inspected"], 2)
        self.assertEqual(report["registered"], ["project"])
        self.assertIn("project", report["boundaries"])

    def test_rules_and_no_git(self):
        self.write(".repo-steward.json", json.dumps({
            "version": 1, "locations": {"tool": "dev/bin"}, "protect": ["Vault/"]}))
        self.write("vault/notes.md")
        self.assertIn("vault", self.call("audit")["skipped"])
        result = self.call("place", "--purpose", "tool", "--name", "x.py")
        self.assertEqual(result["path"], "dev/bin/x.py")
        self.write(".git/HEAD")
        self.call("snapshot", "--path", "x", code=3)
        self.assertFalse(self.call("snapshot", "--no-git", "--path", "x")["git_root"])

    def test_plan_target_appears(self):
        self.write("a.md")
        preview = self.call("plan", "--move", "a.md", "docs/Guide.md")
        self.write("docs/guide.md")
        result = self.call("plan", "--verify", "-", data=preview)
        self.assertEqual(result["pending"], 0)
        self.assertTrue(result["moves"][0]["conflicts"])

    def test_audit(self):
        self.write("debug.py")
        self.write("deploy.ps1", "python debug.py")
        self.write("docs/设计_v2.md", "[guide](missing.md)")
        self.write("src/a.log")
        self.write("lib/a.log")
        before = self.inventory()
        args = ("audit", "--ref", "deploy.ps1", "--ref", "docs/设计_v2.md")
        report = self.call(*args)
        self.assertEqual(report, self.call(*args))
        self.assertEqual(before, self.inventory())
        self.assertEqual(len(report["top"]), 3)
        self.assertIn("同名候选", report["groups"])
        self.assertIn("相对链接", report["groups"])
        self.assertEqual(report["referenced_root"], {"debug.py": ["deploy.ps1"]})
        self.assertNotIn("根目录散落候选", report["groups"])

    def test_map_static_html_only_requested_documents(self):
        self.write("web/assets/a b.png")
        self.write("web/page.html", '<img src="assets/a%20b.png?v=1"><a href="#x">x</a>\n'
                   '<a href="missing.png#fig">x</a><a href="https://example.com/">x</a>'
                   '<img src="//example.com/remote"><a href="../../outside">x</a>')
        self.write("web/other.html", '<base href="https://example.com"><img src="absent.png">')
        self.assertFalse(self.call("audit", "--map")["findings"])
        report = self.call("audit", "--map", "--ref", "web/page.html", "--ref", "web/other.html")
        pubs = report["map"]["publications"]
        self.assertEqual([(f["line"], f["target"]) for f in pubs["issues"]], [(2, "web/missing.png")])
        self.assertEqual(len(pubs["skipped"]), 2)
        self.assertEqual(report["top"][0], "HTML 本地链接")

    def test_map_tex_bibliography_coverage_and_cycles(self):
        self.write("paper/main.tex", r"\documentclass{article}\input{parts/intro}\bibliography{refs}")
        self.write("paper/parts/intro.tex", r"\citep[see]{good, absent}\input{parts/intro} % \include{gone}")
        self.write("paper/refs.bib", "@article{good,\n title={Example}}")
        args = ("audit", "--map", "--ref", "paper/main.tex", "--ref", "paper/parts/intro.tex")
        incomplete = self.call(*args)["map"]["publications"]["manuscripts"]["paper/main.tex"]
        self.assertIsNone(incomplete["unresolved"])
        self.assertEqual(incomplete["incomplete"], ["paper/refs.bib"])
        report = self.call(*args, "--ref", "paper/refs.bib")
        pub = report["map"]["publications"]
        self.assertEqual(pub["manuscripts"]["paper/main.tex"]["unresolved"], ["absent"])
        self.assertEqual([f["rule"] for f in pub["issues"]], ["BibTeX 引用键"])

    def test_map_tex_absent_inputs_and_boundaries(self):
        self.write("main.tex", r"\documentclass{book}\include{lost}\input{../x}\input{\macro}\input{runs/x}")
        self.write("runs/x.tex")
        self.write("unselected.tex", r"\documentclass{book}\input{notchecked}")
        pubs = self.call("audit", "--map", "--ref", "main.tex")["map"]["publications"]
        self.assertEqual([f["target"] for f in pubs["issues"]], ["lost.tex"])
        self.assertEqual(len(pubs["skipped"]), 3)
        self.assertNotIn("unselected.tex", pubs["manuscripts"])
        area = self.call("audit", "--scope", "workspace", "--map", "--ref", "main.tex")["map"]
        self.assertNotIn("publications", area)

    def test_map_separates_entry_evidence_from_duplicates(self):
        self.write("01_notes.md")
        self.write("AGENTs.md")
        self.write("papers/item.pdf")
        self.write("papers/item.md")
        flags = []
        for name in ["first", "next"]:
            self.write(name + "/main.tex", r"\documentclass{book}\input{intro}")
            self.write(name + "/intro.tex", name)
            flags += ["--ref", name + "/main.tex"]
        result = self.call("audit", "--map", *flags)
        layout = result["map"]
        self.assertEqual(layout["entries"]["instructions"], ["AGENTs.md"])
        self.assertEqual(layout["entries"]["numbered_notes"], ["01_notes.md"])
        self.assertEqual(layout["markdown_pdf_pairs"], ["papers/item.md"])
        self.assertEqual(len(layout["separate_entries"]), 2)
        self.assertEqual(len(result["groups"]["同名候选"]), 2)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_parent_coverage_is_explicit_scoped_and_read_only(self):
        parent = self.root.parent
        self.git("-C", str(parent), "init", "-q")
        (parent / "sibling.md").write_text("outside")
        old = self.write("old.md")
        self.write("kept.md")
        self.git("-C", str(parent), "add", "-f", "--", "project", "sibling.md")
        old.unlink()
        self.write(".gitignore", "*.pdf\n")
        self.write("new.pdf")
        self.write("分析.md")
        temp = self.inventory()
        index = (parent / ".git/index").read_bytes()
        self.assertNotIn("parent_coverage", self.call("audit"))
        report = self.call("audit", "--parent-git", parent, "--map")
        self.assertEqual(report["parent_coverage"], dict(indexed=2, tracked_visible=1,
                         missing=["old.md"], ignored=["new.pdf"], untracked=[".gitignore", "分析.md"]))
        self.assertEqual(report["map"]["areas"]["."]["tracked"], 1)
        self.assertEqual(self.inventory(), temp)
        self.assertEqual((parent / ".git/index").read_bytes(), index)

    def test_parent_coverage_refuses_ambiguous_roots(self):
        parent = self.root.parent
        self.call("audit", "--parent-git", parent, code=2)
        self.call("audit", "--parent-git", self.root, code=2)
        self.call("audit", "--parent-git", parent, "--scope", "workspace", code=2)
        self.call("audit", "--parent-git", parent, "--no-git", code=2)
        (parent / ".git").mkdir()
        self.write(".git/HEAD")
        self.call("audit", "--parent-git", parent, code=2)

    def test_map_limits_evidence_to_selected_public_files(self):
        self.write(".repo-steward.json", '{"version":1,"locations":{"tool":"dev/bin"}}')
        self.write("README.md", "[guide](docs/guide.md) [data](runs/out.md)")
        self.write("runs/out.md")
        self.write("docs/guide.md", "public guide")
        self.write("dev/bin/manual.txt", "public guide")
        self.write("other.md", "public guide")
        self.write("a.md", " ")
        self.write("b.md", " ")
        initial = self.inventory()
        flags = ["--ref", "README.md", "--ref", "docs/guide.md", "--ref", "dev/bin/manual.txt",
                 "--ref", "a.md", "--ref", "b.md"]
        layout = self.call("audit", "--map", *flags)["map"]
        self.assertEqual(layout["identical"], [["dev/bin/manual.txt", "docs/guide.md"]])
        self.assertEqual(layout["links"]["README.md"], ["docs/guide.md"])
        self.assertEqual(layout["areas"]["dev"]["configured"], {"tool": "dev/bin"})
        self.assertIn("doc", layout["areas"]["docs"]["hints"])
        self.assertNotIn("runs", layout["areas"])
        self.assertIsNone(layout["areas"]["docs"]["tracked"])
        self.assertNotIn("map", self.call("audit"))
        self.assertIn("runs", self.call("audit", "--map", "--ref", "runs/out.md", code=3)["skipped"])
        self.assertEqual(self.inventory(), initial)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_ignored_scratch_does_not_hide_policy_or_tracked_files(self):
        self.git("init", "-q")
        self.write(".gitignore", ".tmp/\n.cache/\nlogs/\n")
        self.policy()
        for p in [".tmp/c/test_x.py", "tests/test_x.py", ".tmp/c/draft_v2.md", "logs/kept_copy.md",
                  "docs/kept_copy.md", ".cache/test_x.py"]:
            self.write(p)
        self.git("add", "-f", "--", "logs/kept_copy.md")
        report = self.call("audit", "--map")
        self.assertEqual(report["ignored_outputs"], 3)
        self.assertEqual(report["map"]["areas"]["logs"]["tracked"], 1)
        self.assertEqual(sorted(report["groups"]["only_in test_*.py"]), [".cache/test_x.py", ".tmp/c/test_x.py"])
        self.assertEqual(len(report["groups"]["同名候选"]), 1)
        self.assertIn("logs/kept_copy.md", report["groups"]["版本副本候选"])
        self.assertNotIn(".tmp/c/draft_v2.md", report["groups"]["版本副本候选"])
        self.assertIn(".tmp/c/draft_v2.md", self.call("audit", "--no-git")["groups"]["版本副本候选"])

    def test_multiple_skill_packages_and_test_names(self):
        for name in ["audit", "release"]:
            self.write(f".agents/skills/{name}/SKILL.md")
        self.write("tests/runtime-copy.test.cjs")
        self.write(".tmp-inspect.cjs")
        self.assertEqual(self.call("audit")["groups"], {"根目录散落候选": [".tmp-inspect.cjs"]})
        self.policy()
        self.write("probe.py")
        self.write("main.py", "from probe import probe_all")
        result = self.call("audit", "--ref", "main.py")
        self.assertEqual(result["groups"]["deny_root probe.py"], ["probe.py"])

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_output_mirrors_and_tracking_risks(self):
        self.git("init", "-q")
        self.write(".gitignore", "dist/\n")
        for path in ["src/entry.js", "dist/entry.js", "dist/kept.js", "src/kept.js",
                     "tests/renderer-keys.test.cjs", "tests/renderer-settings.spec.ts",
                     ".env.example", "smtp.env.example", ".env.production", "secret.key"]:
            self.write(path)
        self.git("add", "-f", "--", "tests", ".env.example", "smtp.env.example",
                 ".env.production", "secret.key", "dist/kept.js")
        for name in ["settings.css", "settings-i18n.ts", "settings.example.json", "settings.local.ts"]:
            self.write(name)
            self.git("add", "--", name)
        report = self.call("audit")
        self.assertEqual(report["ignored_outputs"], 1)
        self.assertEqual(set(report["groups"]["跟踪风险"]),
                         {".env.production", "secret.key", "settings.local.ts"})
        self.assertEqual(len(report["groups"]["同名候选"]), 1)
        self.assertTrue(report["groups"]["同名候选"][0].endswith("/kept.js"))
        self.assertIn(".env.example", report["skipped"])
        self.assertEqual(len(self.call("audit", "--no-git")["groups"]["同名候选"]), 2)

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-c", "core.hooksPath=NUL" if os.name == "nt" else "core.hooksPath=/dev/null",
                        *args], cwd=self.root, check=True, env=env, capture_output=True)

    def test_move(self):
        guide = self.write("old.md")
        self.write("README.md", "[guide](old.md)")
        preview = self.call("plan", "--move", "old.md", "new.md", "--ref", "README.md")
        self.assertEqual(preview["moves"][0]["callers"], ["README.md"])
        self.assertEqual(preview["pending"], 1)
        verify = lambda: self.call("plan", "--verify", "-", data=preview)
        self.assertEqual(verify()["pending"], 1)
        self.write("old.md", "different")
        self.assertEqual(verify()["pending"], 0)
        self.write("old.md")
        self.write("README.md", "changed")
        self.assertEqual(verify()["pending"], 0)
        self.write("README.md", "[guide](old.md)")
        baseline = self.call("snapshot", "--path", "old.md")
        guide.rename(self.root / "new.md")
        self.assertEqual(verify()["pending"], 0)
        report = self.call("check", "--path", "old.md", "--baseline", "-", "--ref", "README.md", data=baseline)
        self.assertIn("旧址引用", report["groups"])
        self.write("README.md", "[guide](new.md)")
        self.assertEqual(self.call("audit", "--ref", "README.md")["findings"], [])
        (self.root / "new.md").rename(guide)
        self.write("README.md", "[guide](old.md)")
        self.assertEqual(verify()["pending"], 1)

    def test_after_requires_verified_whole_batch_and_correct_bytes(self):
        first = self.write("a.md", "a")
        second = self.write("b.md", "b")
        preview = self.call("plan", "--move", "a.md", "c.md", "--move", "b.md", "d.md")
        args = ("plan", "--after", "-")
        self.call(*args, data=preview, code=2)
        before = self.call("plan", "--verify", "-", data=preview)
        self.call(*args, "--ref", "a.md", data=before, code=2)
        first.rename(self.root / "c.md")
        partial = self.call(*args, data=before, code=1)
        self.assertEqual([r["hash_matches"] for r in partial["relocations"]], [True, False])
        second.rename(self.root / "d.md")
        self.write("d.md", "changed")
        self.assertFalse(self.call(*args, data=before, code=1)["passed"])
        self.write("d.md", "b")
        initial = self.inventory()
        result = self.call(*args, data=before)
        self.assertTrue(result["passed"])
        self.assertNotIn("states", result)
        self.assertEqual(self.inventory(), initial)
        self.write("b.md", "unexpected")
        self.call(*args, data=before, code=1)

    def test_after_reports_stale_links_and_changed_callers(self):
        source = self.write("old.md", "guide")
        ref = self.write("README.md", "[guide](old.md)")
        preview = self.call("plan", "--move", "old.md", "new.md", "--ref", "README.md")
        before = self.call("plan", "--verify", "-", data=preview)
        source.rename(self.root / "new.md")
        args = ("plan", "--after", "-")
        result = self.call(*args, data=before, code=1)
        self.assertEqual(result["broken_links"][0]["target"], "old.md")
        self.assertEqual(result["relocations"][0]["possible_old_callers"], ["README.md"])
        self.write("README.md", "[guide](new.md)")
        self.assertEqual(self.call(*args, data=before)["changed_references"], ["README.md"])
        ref.unlink()
        self.assertFalse(self.call(*args, data=before, code=3)["passed"])

    def test_after_detects_silent_markdown_retargeting(self):
        guide = self.write("guide.md", "[intro](intro.md)")
        intro = self.write("intro.md", "correct")
        wrong = self.write("docs/intro.md", "unrelated")
        flags = ("plan", "--move", "guide.md", "docs/guide.md", "--ref", "guide.md")
        preview = self.call(*flags)
        before = self.call("plan", "--verify", "-", data=preview)
        guide.rename(self.root / "docs/guide.md")
        result = self.call("plan", "--after", "-", data=before, code=1)
        self.assertFalse(result["broken_links"])
        self.assertEqual(result["retargeted_links"], [
            {"document": "docs/guide.md", "before": "intro.md", "after": "docs/intro.md"}])
        (self.root / "docs/guide.md").rename(guide)
        wrong.unlink()
        preview = self.call(*flags, "--move", "intro.md", "docs/intro.md")
        before = self.call("plan", "--verify", "-", data=preview)
        guide.rename(self.root / "docs/guide.md")
        intro.rename(self.root / "docs/intro.md")
        self.assertTrue(self.call("plan", "--after", "-", data=before)["passed"])

    def test_handoff_and_temporary_files(self):
        self.assertNotIn("path", self.call("place", "--purpose", "summary"))
        self.assertEqual(self.call("place", "--purpose", "handoff")["path"], "HANDOFF.md")
        self.call("place", "--purpose", "handoff", "--module", "src", code=2)
        self.assertFalse(self.inventory())
        self.write("HANDOFF.md")
        self.write(".repo-steward.json", '{"version":1,"locations":{"temp":"scratch"}}')
        self.assertEqual(self.call("place", "--purpose", "handoff")["kind"], "file")
        for name in ["probe.py", "trace.log"]:
            candidate = self.call("place", "--purpose", "temp", "--task", "io", "--name", name)
            self.assertEqual(candidate["path"], "scratch/io/" + name)
        self.assertEqual(self.call("audit", "--map")["map"]["structure"]["handoffs"], ["HANDOFF.md"])

    def test_depth_is_advisory_and_exempts_local_outputs(self):
        self.write(".repo-steward.json", '{"version":1,"max_depth":3,"locations":{"temp":"localwork"}}')
        for area in ("docs", "data", "logs", "runs", "deps", "localwork", "eval-runs"):
            self.write(area + "/a/b/c/doc.md")
        self.write("src/a/b/mod.py")
        shape = self.call("audit", "--map")["map"]["structure"]
        self.assertEqual(shape["deep_directories"], {"docs/a/b/c": 4})
        self.assertEqual(shape["deepest"], 4)
        target = "src/a/b/c/mod.py"
        self.assertEqual(self.call("snapshot", "--new", target)["depth_advice"], {target: 4})
        self.assertIn(target, self.call("plan", "--move", "src/a/b/mod.py", target)["depth_advice"])
        self.assertIn(target, self.call("place", "--module", "src/a/b/c", "--name", "mod.py",
                                        "--purpose", "entry")["depth_advice"])
        self.write(target)
        self.assertIn(target, self.call("check", "--path", target)["depth_advice"])
        for value in [2, 6, True, 3.5]:
            self.write(".repo-steward.json", json.dumps(dict(version=1, max_depth=value)))
            self.call("audit", code=2)

    def test_fragment_candidates_are_not_policy_violations(self):
        self.write("docs/README.md")
        self.write("docs/test-write-probe.md", "test")
        for i in range(3):
            self.write(f"docs/note{i}.md", "a"*1500)
            self.write(f"logs/record{i}.md")
        for i in range(8):
            self.write(f"slides/{i}-card.md", "x"*2600)
        initial = self.inventory()
        report = self.call("audit", "--map")
        shape = report["map"]["structure"]
        self.assertEqual(shape["tiny_documents"], ["docs/test-write-probe.md"])
        self.assertEqual([(g["directory"], g["count"]) for g in shape["document_clusters"]],
                         [("docs", 4), ("slides", 8)])
        self.assertEqual(initial, self.inventory())
        self.assertEqual(report["findings"], [])

    def test_after_rejects_wrong_existing_markdown_html_and_json_targets(self):
        src = self.write("old.md")
        self.write("other.md")
        refs = ["README.md", "index.html", "catalog.json"]
        def update(target):
            self.write(refs[0], f"[x]({target}#abc)")
            self.write(refs[1], f'<a href="{target}?v=1">x</a>')
            self.write(refs[2], json.dumps({"assets": [{"source": target}]}))
        update("old.md")
        preview = self.call("plan", "--move", "old.md", "new.md",
                            *[a for ref in refs for a in ("--ref", ref)])
        before = self.call("plan", "--verify", "-", data=preview)
        src.rename(self.root / "new.md")
        update("other.md")
        wrong = self.call("plan", "--after", "-", data=before, code=1)
        self.assertEqual({m["document"] for m in wrong["missing_references"]}, set(refs))
        self.assertEqual(wrong["broken_links"], [])
        update("new.md")
        self.assertTrue(self.call("plan", "--after", "-", data=before)["passed"])

    def test_markdown_examples_are_not_live_references(self):
        self.write("old.md")
        self.write("README.md",
                   '`[sample](missing.md)` [live](old.md) ``[sample](old.md)``\n'
                   '~~~md\n[example](missing.md)\n~~~\n'
                   '```\n[x](old.md)\n```\n')
        audit = self.call("audit", "--ref", "README.md", "--map")
        self.assertEqual(audit["map"]["links"]["README.md"], ["old.md"])
        self.assertEqual(audit["findings"], [])
        preview = self.call("plan", "--move", "old.md", "new.md", "--ref", "README.md")
        self.assertEqual(preview["links"], [["README.md", "old.md"]])

    def test_old_move_plan_cannot_certify_new_reference_checks(self):
        src = self.write("old.md")
        self.write("other.md")
        self.write("README.md", '[guide](old.md "Title")')
        preview = self.call("plan", "--move", "old.md", "new.md", "--ref", "README.md")
        verified = self.call("plan", "--verify", "-", data=preview)
        for plan in (preview, verified):
            plan.pop("plan_format")
            plan["links"] = []
        self.call("plan", "--verify", "-", data=preview, code=2)
        src.rename(self.root / "new.md")
        self.write("README.md", '[guide](other.md "Title")')
        failed = self.call("plan", "--after", "-", data=verified, code=2)
        self.assertNotIn("passed", failed)
        self.call("check", "--path", "new.md", "--baseline", "-", data=verified, code=2)

    def test_after_checks_inline_titles_spacing_and_angle_destinations(self):
        source = self.write("first (draft).md")
        self.write("other.md")

        def update(path):
            encoded = path.replace(" ", "%20")
            self.write("README.md", "\n".join([
                f'[a]({encoded} "Read me")', f"[b]({encoded} 'Guide')",
                f"![c](<{path}#start>)", f"[d](  {encoded}  )",
                f'[e](<{path}> "Details")', f"[f]({encoded} (more))",
                '[external](https://example.org/first.md "External")']))

        update(source.name)
        preview = self.call("plan", "--move", source.name, "new.md", "--ref", "README.md")
        self.assertEqual(len(preview["links"]), 6)
        before = self.call("plan", "--verify", "-", data=preview)
        source.rename(self.root / "new.md")
        update("other.md")
        wrong = self.call("plan", "--after", "-", data=before, code=1)
        self.assertEqual(wrong["missing_references"],
                         [{"document": "README.md", "expected": "new.md", "count": 6}])
        update("new.md")
        self.assertTrue(self.call("plan", "--after", "-", data=before)["passed"])

    def test_consolidate_angle_link_checks_title_fragment_and_target(self):
        self.write("paper draft.md")
        self.write("notes/a.md", '[paper](<../paper draft.md#intro> "Guide")')
        self.write("notes/b.md", "Next steps")
        args = ("consolidate", "--source", "notes/a.md", "--source", "notes/b.md",
                "--draft", "combined.md")
        self.write("combined.md", '[paper](<paper draft.md#intro> "Guide")\nNext steps')
        self.assertTrue(self.call(*args)["preserved"])
        self.write("combined.md", '[paper](<paper draft.md#other> "Guide")\nNext steps')
        self.assertTrue(self.call(*args, code=1)["lost_links"])
        self.write("combined.md", '[paper](<paper draft.md#intro> "Changed")\nNext steps')
        self.assertTrue(self.call(*args, code=1)["missing"])

    def test_consolidate_reports_overlap_and_private_text_stays_local(self):
        self.write("docs/a.md", "# Overview\nShared marker ABC42.\nOne caveat.")
        self.write("docs/b.md", "# Overview\nShared marker ABC42.\nSecond caveat.")
        self.write("index.md", "[a](docs/a.md)")
        initial = self.inventory()
        args = ("consolidate", "--source", "docs/a.md", "--source", "docs/b.md", "--ref", "index.md")
        report = self.call(*args)
        self.assertEqual(len(report["shared"]), 2)
        self.assertEqual([r["line"] for r in report["unique"]], [3, 3])
        self.assertEqual(report["possible_callers"]["docs/a.md"], ["index.md"])
        self.assertNotIn("ABC42", json.dumps(report))
        self.assertEqual(self.inventory(), initial)
        self.write("draft.md", "# Overview\nShared marker ABC42.\nOne caveat.\nSecond caveat.")
        after = self.call(*args, "--draft", "draft.md")
        self.assertTrue(after["preserved"])
        self.assertEqual(len(after["matched"]), 4)
        self.assertFalse(after["added"])

    def test_consolidate_similar_is_not_equivalent(self):
        self.write("a.md", "# 数值\n年度试验的验收成功率必须至少达到 95% 才允许发布。")
        self.write("b.md", "# 数值\n年度试验的验收成功率必须至少达到 85% 才允许发布。")
        args = ("consolidate", "--source", "a.md")
        candidate = self.call(*args, "--source", "b.md")
        self.assertTrue(candidate["similar"][0]["numbers_changed"])
        report = self.call(*args, "--draft", "b.md", code=1)
        self.assertFalse(report["preserved"])
        self.assertEqual(report["missing"][0][0]["section"], 1)
        self.assertEqual(report["added"][0]["line"], 2)
        self.assertEqual(report["similar"][0]["left"]["line"], 2)

    def test_consolidate_relocation_citation_and_anchor(self):
        self.write("a/info.md")
        self.write("b/info.md")
        self.write("a/note.md", "[doc](info.md#x)\n[source](https://example.org/a)")
        args = ("consolidate", "--source", "a/note.md", "--draft", "b/guide.md")
        self.write("b/guide.md", "[doc](info.md#x)")
        wrong = self.call(*args, code=1)
        self.assertEqual(len(wrong["lost_links"]), 2)
        self.assertFalse(wrong["unresolved_links"])
        self.write("b/guide.md", "[doc](../a/info.md#y)\n[source](https://example.org/a)")
        self.assertEqual(len(self.call(*args, code=1)["lost_links"]), 1)
        self.write("b/guide.md", "[doc](../a/info.md#x)\n[source](https://example.org/a)")
        self.assertTrue(self.call(*args)["preserved"])
        (self.root / "a/info.md").unlink()
        self.assertEqual(self.call(*args, code=1)["unresolved_links"][0]["status"], "missing")

    def test_consolidate_flags_swapped_conditions_even_when_all_lines_remain(self):
        self.write("a.md", "## Production\n95%\n## Sandbox\n80%")
        self.write("b.md", "## Production\n80%\n## Sandbox\n95%")
        result = self.call("consolidate", "--source", "a.md", "--draft", "b.md", code=1)
        self.assertFalse(result["missing"])
        self.assertEqual(len(result["context_changes"]), 2)
        self.assertFalse(result["preserved"])

    def test_consolidate_preserves_fenced_code_as_a_unit(self):
        code = "~~~python\n# Example [x](unused.md)\n    x = 1\n~~~"
        self.write("a.md", code)
        self.write("b.md", code)
        args = ("consolidate", "--source", "a.md", "--draft", "b.md")
        report = self.call(*args)
        self.assertEqual(report["source_links"], 0)
        self.assertEqual(report["matched"][0]["source"][0]["end"], 4)
        self.write("b.md", code.replace("    ", ""))
        self.assertEqual(self.call(*args, code=1)["missing"][0][0]["kind"], "code")
        self.write("b.md", "~~~\nno end")
        self.call(*args, code=2)

    def test_consolidate_rejects_incomplete_inputs(self):
        self.write("a.md")
        self.write("empty.md", " \n")
        args = ("consolidate", "--source", "a.md")
        self.call(*args, code=2)
        for p in ["A.md", "a.md", "../x.md", "empty.md", "image.png"]:
            self.call(*args, "--draft", p, code=2)
        for p in ["missing.md", "runs/note.md", "private.md"]:
            self.assertFalse(self.call(*args, "--draft", p, code=3)["complete"])

    def test_clashes(self):
        self.write("a")
        self.write("b")
        self.write("docs/Guide.md")
        for dest in ["a", "docs/guide.md", "docs/Guide.md", "b/c", "Docs/page"]:
            self.assertEqual(self.call("plan", "--move", "a", dest)["pending"], 0)
        self.assertEqual(self.call("plan", "--move", "a", "x", "--move", "b", "X")["pending"], 0)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_git(self):
        self.git("init", "-q")
        self.policy()
        self.write(".gitignore", ".tmp/\n")
        self.write("logs/a.log")
        self.write("logs/old.log")
        self.git("add", "--", "logs/old.log")
        paths = ["logs/a.log", "logs/old.log", "src/x.py", ".tmp/trace", ".env"]
        flags = [arg for p in paths for arg in ("--path", p)]
        before = self.call("snapshot", *flags)
        for p in paths[2:]:
            self.write(p)
        self.git("add", "--", "logs/a.log", ".env")
        self.write("logs/a.log", "modified again")
        self.write("unrelated.log")
        inventory = self.inventory()
        report = self.call("check", *flags, "--baseline", "-", data=before, code=1)
        self.assertEqual(report["states"]["logs/a.log"]["git"], "AM")
        self.assertEqual(report["states"][".tmp/trace"]["git"], "!!")
        self.assertEqual(report["states"]["src/x.py"]["git"], "??")
        self.assertNotIn("unrelated.log", str(report))
        self.assertEqual({f["path"] for f in report["findings"] if f["block"]}, {"logs/a.log", ".env"})
        self.assertIn(".env", self.call("audit")["groups"]["deny_tracked .env"])
        self.assertEqual(self.inventory(), inventory)


if __name__ == "__main__":
    unittest.main()
