"""Fixes from the v0.3 review: Windows shims, sandboxed evaluators, honest
cleanup, red gates, routing, waivers, model detection."""
import json
import subprocess
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

from support import CLI
from test_v03 import Project


class WindowsShimTests(Project):
    def test_gate_finds_script_shim_on_path(self):
        bin_dir = Path(self.temp.name) / "bin"
        bin_dir.mkdir()
        if os.name == "nt":
            (bin_dir / "loopshim.cmd").write_text("@exit /b 0\r\n")
        else:
            shim = bin_dir / "loopshim"
            shim.write_text("#!/bin/sh\nexit 0\n")
            shim.chmod(0o755)
        path, profile = self.init()
        profile["checks"][0]["argv"] = ["loopshim", "test"]
        path.write_text(json.dumps(profile))
        with mock.patch.dict(os.environ, {"PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}):
            result = self.call("baseline")
        self.assertEqual(result["checks"][0]["status"], "pass", result)


FAKE_CLI = r'''
import json, os, sys
from pathlib import Path
sys.stdin.read()
Path("evaluator-scratch.txt").write_text("experiment")
touch = os.environ.get("LOOP_FAKE_TOUCH")
if touch:
    Path(touch).write_text("tampered")
print(json.dumps({"session_id": "fake-" + os.urandom(4).hex(), "result": os.getcwd(),
                  "modelUsage": {"small-model": {"outputTokens": 10}, "main-model": {"outputTokens": 900}}}))
'''


class EvaluatorSandboxTests(Project):
    def fake_claude(self):
        bin_dir = Path(self.temp.name) / "fakebin"
        bin_dir.mkdir()
        script = bin_dir / "fake_claude.py"
        script.write_text(FAKE_CLI)
        if os.name == "nt":
            (bin_dir / "claude.cmd").write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        else:
            shim = bin_dir / "claude"
            shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
            shim.chmod(0o755)
        return {"PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}

    def submitted(self, author_host="codex"):
        self.init()
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y", "--author-host", author_host)
        return self.call("submit", "--run", run["id"])

    def test_code_reviewer_runs_in_disposable_worktree(self):
        run = self.submitted()
        prompt = self.root / ".loop/prompt.md"
        prompt.write_text("review")
        with mock.patch.dict(os.environ, self.fake_claude()):
            state = self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", prompt)
        worker = next(w for w in state["workers"].values() if w["role"] == "review")
        self.assertEqual((worker["host"], worker["access"], worker["model"]), ("claude", "scratch", "main-model"))
        scratch = Path(Path(worker["result"]).read_text())
        self.assertNotEqual(scratch.resolve(), self.root.resolve())
        self.assertFalse(scratch.exists())
        self.assertFalse((self.root / "evaluator-scratch.txt").exists())
        self.assertEqual(self.git("worktree", "list").count("\n"), 0)

    def test_evaluator_that_touches_candidate_is_rejected(self):
        run = self.submitted()
        prompt = self.root / ".loop/prompt.md"
        prompt.write_text("review")
        env = {**self.fake_claude(), "LOOP_FAKE_TOUCH": str(self.root / "app.py")}
        with mock.patch.dict(os.environ, env):
            error = self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", prompt, code=2)
        self.assertIn("changed the candidate", error["error"])

    def test_native_author_needs_declared_harness(self):
        run = self.submitted(author_host="native")
        prompt = self.root / ".loop/prompt.md"
        prompt.write_text("review")
        self.assertIn("--author-host", self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", prompt, code=2)["error"])

    def test_claude_evaluator_allowlist(self):
        from loop_workers import launch_argv
        argv = launch_argv("claude", Path("."), Path("."), None, "scratch", [], commands=[["npm", "test"]])
        allowed = argv[argv.index("--allowedTools") + 1:argv.index("--disallowedTools")]
        denied = argv[argv.index("--disallowedTools") + 1:]
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertNotIn("Bash", allowed)
        self.assertIn("Bash(npm test:*)", allowed)
        self.assertIn("Bash(git push:*)", denied)
        self.assertIn("Edit", denied)
        read = launch_argv("claude", Path("."), Path("."), None, "read", [])
        self.assertNotIn("Bash(git checkout:*)", read)


class CleanupVerificationTests(Project):
    def test_docker_kind_without_docker_is_not_checked(self):
        self.init()
        with mock.patch.dict(os.environ, {"PATH": str(Path(self.temp.name) / "empty")}):
            result = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "absent", "--kind", "docker-container", "--name", "loop-x"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "not_checked")

    def test_path_kind_checks_the_run_worktree(self):
        self.init(gates=False)
        worktree = Path(self.temp.name) / "wt"
        self.git("worktree", "add", "-b", "wt", str(worktree))
        run = self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "a", "--workspace", worktree)
        name = "loop-" + run["id"] + "-scratch"
        (worktree / name).write_text("left behind")
        spec = self.root / ".loop/spec.json"
        spec.write_text(json.dumps({"name": name, "cleanup": [sys.executable, "-c", "pass"], "verify_absent": "path"}))
        self.call("resource", "--run", run["id"], "--spec", spec)
        state = self.call("resource", "--run", run["id"], "--cleanup")
        self.assertEqual(state["resources"][name]["status"], "cleanup_failed")


class JudgmentTests(Project):
    def test_red_gate_decides_without_evaluators(self):
        path, profile = self.init()
        profile["checks"][0]["argv"] = [sys.executable, "-c", "raise SystemExit(3)"]
        path.write_text(json.dumps(profile))
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y")
        self.assertEqual(self.call("submit", "--run", run["id"], code=1)["gate"]["status"], "fail")
        done = self.call("finish", "--run", run["id"])
        self.assertEqual((done["status"], done["phase"]), ("active", "needs_work"))
        self.assertEqual(done["completion"]["missing"], [])
        self.assertIn("gate: unit fail", done["completion"]["blockers"])

    def test_user_waiver_lets_an_uncheckable_criterion_pass(self):
        self.init(gates=False)
        artifact = self.root / "report.md"
        artifact.write_text("answer")
        run = self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "Answered", "--criterion", "Checked against paywalled archive", "--max-rounds", "1")
        submitted = self.call("submit", "--run", run["id"], "--artifact", artifact)
        report = json.loads(self.report(submitted, "r1"))
        report["verdict"] = "blocked"
        report["criteria"][1] = {"id": "AC-2", "status": "not_checked", "evidence": ["Archive needs a subscription"]}
        self.call("review", "--run", run["id"], "--report", "-", stdin=json.dumps(report))
        self.assertEqual(self.call("finish", "--run", run["id"])["status"], "exhausted")
        self.call("waive", "--run", run["id"], "--criterion", "AC-3", "--reason", "x", code=2)
        self.call("waive", "--run", run["id"], "--criterion", "AC-2", "--reason", "User: archive unavailable, accept without it")
        done = self.call("finish", "--run", run["id"])
        self.assertEqual(done["status"], "ready")
        self.assertIn("waived by user: AC-2", done["completion"]["notes"])

    def test_finish_notes_missing_cross_harness_review(self):
        self.init(gates=False)
        artifact = self.root / "report.md"
        artifact.write_text("answer")
        run = self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "a", "--author-host", "claude")
        submitted = self.call("submit", "--run", run["id"], "--artifact", artifact)
        self.call("review", "--run", run["id"], "--report", "-", stdin=self.report(submitted, "native-reviewer"))
        notes = self.call("finish", "--run", run["id"])["completion"]["notes"]
        self.assertIn("cross-harness review not shown: reviewer or author harness unknown", notes)


class DefaultsTests(Project):
    def test_settings_init_creates_personal_defaults_without_a_project(self):
        created = self.call("settings", "--init")
        self.assertTrue(created["created"])
        path = Path(os.environ["AGENT_LOOP_HOME"]) / "defaults.json"
        self.assertEqual(created["personal_defaults"], str(path))
        self.assertIn("routing", json.loads(path.read_text())["review"])
        self.assertFalse(self.call("settings", "--init")["created"])


class InstalledPathTests(Project):
    def test_mode_criteria_templates_start_runs_from_outside_the_project(self):
        from test_v03 import TEMPLATES
        from loop_schema import validate_criteria
        for mode in ("design", "research", "learning"):
            validate_criteria(json.loads((TEMPLATES / f"criteria-{mode}.json").read_text()))
        self.init(gates=False)
        run = self.call("start", "--mode", "design", "--brief-text", "b", "--criteria", TEMPLATES / "criteria-design.json")
        self.assertEqual(len(run["criteria"]), 4)
        outside = Path(self.temp.name) / "elsewhere.json"
        outside.write_text("[]")
        self.call("start", "--mode", "design", "--brief-text", "b", "--criteria", outside, code=2)
