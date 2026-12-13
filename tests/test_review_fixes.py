"""Fixes from the v0.3 review: Windows shims, sandboxed evaluators, honest
cleanup, red gates, routing, waivers, model detection."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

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
