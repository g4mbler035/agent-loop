"""Fixes from the v0.3 review: Windows shims, sandboxed evaluators, honest
cleanup, red gates, routing, waivers, model detection."""
import json
import subprocess
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

from support import CLI, profile_path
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
import json, os, subprocess, sys, time
from pathlib import Path
sys.stdin.read()
Path("evaluator-scratch.txt").write_text("experiment")
touch = os.environ.get("LOOP_FAKE_TOUCH")
if touch:
    Path(touch).write_text("tampered")
if os.environ.get("LOOP_FAKE_BRANCH"):
    subprocess.run(["git", "branch", "evaluator-made"], check=True)
time.sleep(float(os.environ.get("LOOP_FAKE_SLEEP", "0")))
seen = {"cwd": os.getcwd(), "marker": Path("setup-marker").exists(), "env": Path(".env").exists(), "argv": sys.argv[1:]}
print(json.dumps({"session_id": "fake-" + os.urandom(4).hex(), "result": json.dumps(seen),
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
        self.assertEqual((worker["host"], worker["access"], worker["model"]), ("claude", "review", "main-model"))
        scratch = Path(json.loads(Path(worker["result"]).read_text())["cwd"])
        self.assertNotEqual(scratch.resolve(), self.root.resolve())
        # v0.4: the scratch checkout is stable per run and role, so a resumed session finds it.
        self.assertEqual(scratch.resolve(), (self.root / ".loop/worktrees/.scratch" / f"{run['id']}-review").resolve())
        listed = [Path(line[9:]).resolve() for line in self.git("worktree", "list", "--porcelain").splitlines() if line.startswith("worktree ")]
        self.assertIn(scratch.resolve(), listed)
        self.assertFalse((self.root / "evaluator-scratch.txt").exists())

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
        argv = launch_argv("claude", Path("."), Path("."), None, "review", [], commands=[["npm", "test"]])
        allowed = argv[argv.index("--allowedTools") + 1:argv.index("--disallowedTools")]
        denied = argv[argv.index("--disallowedTools") + 1:]
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertNotIn("Bash", allowed)
        self.assertIn("Bash(npm test:*)", allowed)
        self.assertIn("Bash(git push:*)", denied)
        self.assertIn("Edit", denied)
        read = launch_argv("claude", Path("."), Path("."), None, "read", [])
        self.assertNotIn("Bash(git apply:*)", read)


class CleanupVerificationTests(Project):
    def test_docker_kind_without_docker_is_not_checked(self):
        self.init()
        with mock.patch.dict(os.environ, {"PATH": str(Path(self.temp.name) / "empty")}):
            result = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "--full", "absent", "--kind", "docker-container", "--name", "loop-x"], capture_output=True, text=True)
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
        self.assertEqual(self.call("finish", "--run", run["id"])["status"], "blocked")  # A blocked verdict spends no round.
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
        import tomllib
        path = Path(os.environ["AGENT_LOOP_HOME"]) / "config.toml"
        self.assertEqual(created["global_config"], str(path))
        self.assertIn("routing", tomllib.loads(path.read_text())["review"])
        self.assertFalse(self.call("settings", "--init")["created"])


class InstalledPathTests(Project):
    def test_mode_criteria_templates_start_runs_from_outside_the_project(self):
        from test_v03 import TEMPLATES
        from loop_schema import validate_criteria
        for mode in ("design", "research", "learning"):
            validate_criteria(json.loads((TEMPLATES / f"criteria-{mode}.json").read_text()))
        self.init(gates=False)
        run = self.call("start", "--mode", "design", "--brief-text", "b", "--criteria", TEMPLATES / "criteria-design.json")
        self.assertEqual(len(run["criteria"]), 7)
        outside = Path(self.temp.name) / "elsewhere.json"
        outside.write_text("[]")
        self.call("start", "--mode", "design", "--brief-text", "b", "--criteria", outside, code=2)


class LaunchedEvaluatorTests(EvaluatorSandboxTests):
    def prompt(self):
        prompt = self.root / ".loop/prompt.md"
        prompt.write_text("evaluate")
        return prompt

    def evaluation(self, **fields):
        path = profile_path(self.root)
        profile = json.loads(path.read_text())
        profile["evaluation"] = fields
        path.write_text(json.dumps(profile))

    def test_scratch_gets_copied_files_and_setup(self):
        (self.root / ".gitignore").write_text(".env\n")
        self.git("add", ".gitignore")
        self.git("commit", "-m", "ignore env")
        (self.root / ".env").write_text("TOKEN=test")
        run = self.submitted()
        self.evaluation(scratch_copy=[".env"], scratch_setup=[[sys.executable, "-c", "open('setup-marker', 'w')"]])
        # Profile is snapshotted at start, so start a fresh run on the same commit.
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y", "--author-host", "codex")
        self.call("submit", "--run", run["id"])
        with mock.patch.dict(os.environ, self.fake_claude()):
            state = self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", self.prompt())
        worker = next(w for w in state["workers"].values() if w["role"] == "review")
        seen = json.loads(Path(worker["result"]).read_text())
        self.assertTrue(seen["marker"] and seen["env"], seen)

    def test_ref_changes_are_rejected(self):
        run = self.submitted()
        with mock.patch.dict(os.environ, {**self.fake_claude(), "LOOP_FAKE_BRANCH": "1"}):
            error = self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", self.prompt(), code=2)
        self.assertIn("refs", error["error"])

    def test_acceptance_launch_needs_profile_commands(self):
        self.init()
        self.evaluation(acceptance_launch=True, acceptance_commands=[["docker", "compose", "up"]], acceptance_network=True)
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y", "--author-host", "codex")
        self.call("submit", "--run", run["id"])
        with mock.patch.dict(os.environ, self.fake_claude()):
            state = self.call("worker-launch", "--run", run["id"], "--role", "acceptance", "--prompt", self.prompt())
        worker = next(w for w in state["workers"].values() if w["role"] == "acceptance")
        argv = json.loads(Path(worker["result"]).read_text())["argv"]
        self.assertIn("Bash(docker compose up:*)", argv)
        self.assertTrue(any("loopctl.py:*)" in a for a in argv))

    def test_acceptance_launch_refused_without_profile(self):
        run = self.submitted()
        error = self.call("worker-launch", "--run", run["id"], "--role", "acceptance", "--prompt", self.prompt(), code=2)
        self.assertIn("native subagent", error["error"])

    def test_codex_acceptance_gets_registry_and_network(self):
        from loop_workers import launch_argv
        argv = launch_argv("codex", Path("w"), Path("d"), None, "acceptance", [], write_dirs=["/state"], network=True)
        self.assertIn("--add-dir", argv)
        self.assertIn("sandbox_workspace_write.network_access=true", argv)

    def test_reviewer_and_checker_launch_in_parallel(self):
        self.init()
        self.evaluation(acceptance_launch=True, acceptance_commands=[["curl"]])
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y", "--author-host", "codex")
        self.call("submit", "--run", run["id"])
        env = {**os.environ, **self.fake_claude(), "LOOP_FAKE_SLEEP": "1.5"}
        processes = [subprocess.Popen([sys.executable, str(CLI), "--project", str(self.root), "--full", "worker-launch", "--run", run["id"], "--role", role, "--prompt", str(self.prompt())],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) for role in ("review", "acceptance")]
        outputs = [p.communicate(timeout=60) for p in processes]
        self.assertEqual([p.returncode for p in processes], [0, 0], outputs)
        roles = sorted(w["role"] for w in self.call("status", "--run", run["id"])["workers"].values())
        self.assertEqual(roles, ["acceptance", "review"])


class SmallFixTests(Project):
    def test_settings_outside_a_project_leaves_no_files(self):
        self.call("settings", "--init")
        self.assertFalse((self.root / ".loop").exists())

    def test_any_author_harness_name_is_accepted(self):
        self.init()
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y", "--author-host", "copilot")
        self.assertEqual(run["author_host"], "copilot")
        bad = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "--full", "start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y", "--author-host", "Bad Name"], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("lowercase", bad.stderr)


class WaiverLimitTests(Project):
    def setup_round(self, status, unattended=False):
        self.init(gates=False)
        artifact = self.root / "report.md"
        artifact.write_text("answer")
        args = ["start", "--mode", "research", "--brief-text", "q", "--criterion", "a", "--criterion", "b"] + (["--unattended"] if unattended else [])
        run = self.call(*args)
        submitted = self.call("submit", "--run", run["id"], "--artifact", artifact)
        report = json.loads(self.report(submitted, "r1"))
        report["verdict"] = "revise"
        report["criteria"][1] = {"id": "AC-2", "status": status, "evidence": ["x"]}
        self.call("review", "--run", run["id"], "--report", "-", stdin=json.dumps(report))
        return run["id"]

    def test_failed_criterion_cannot_be_waived(self):
        run_id = self.setup_round("fail")
        self.assertIn("not_checked", self.call("waive", "--run", run_id, "--criterion", "AC-2", "--reason", "r", code=2)["error"])

    def test_unattended_run_cannot_waive(self):
        run_id = self.setup_round("not_checked", unattended=True)
        self.assertIn("user", self.call("waive", "--run", run_id, "--criterion", "AC-2", "--reason", "r", code=2)["error"])

    def test_pr_template_has_waived_line(self):
        from test_v03 import TEMPLATES
        self.assertIn("Waived:", (TEMPLATES / "pr-body.md").read_text())


class DefaultCriteriaTests(unittest.TestCase):
    def test_mode_defaults_are_not_copies_of_examples(self):
        from test_v03 import TEMPLATES
        from support import ROOT
        for mode in ("design", "research", "learning"):
            self.assertNotEqual((TEMPLATES / f"criteria-{mode}.json").read_text(), (ROOT / "examples" / mode / "feature.toml").read_text(), mode)


FAKE_CODEX_LIMIT = r'''
import json, sys
sys.stdin.read()
print(json.dumps({"type": "thread.started", "thread_id": "t-1"}))
print(json.dumps({"type": "item.completed", "item": {"type": "error", "message": "Skill descriptions were shortened to fit"}}))
print(json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit. Try again in 3 hours."}}))
sys.exit(1)
'''


class WorkerFailureTests(EvaluatorSandboxTests):
    def fake_codex(self, body):
        bin_dir = Path(self.temp.name) / "codexbin"
        bin_dir.mkdir(exist_ok=True)
        script = bin_dir / "codex_fake.py"
        script.write_text(body)
        if os.name == "nt":
            (bin_dir / "codex.cmd").write_text(f'@"{sys.executable}" "{script}" %*\r\n')
        else:
            launcher = bin_dir / "codex"
            launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
            launcher.chmod(0o755)
        return {"PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}

    def launch_research(self, env):
        self.init(gates=False)
        artifact = self.root / "report.md"
        artifact.write_text("answer")
        run = self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "a", "--author-host", "claude")
        self.call("submit", "--run", run["id"], "--artifact", artifact)
        prompt = self.root / ".loop/prompt.md"
        prompt.write_text("review")
        with mock.patch.dict(os.environ, env):
            return subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "--full", "worker-launch", "--run", run["id"], "--role", "review", "--prompt", str(prompt)],
                                  capture_output=True, text=True, env={**os.environ, **env})

    def test_usage_limit_is_reported_as_worker_unavailable(self):
        result = self.launch_research(self.fake_codex(FAKE_CODEX_LIMIT))
        self.assertEqual(result.returncode, 2)
        error = json.loads(result.stderr)
        self.assertEqual(error["reason"], "worker_unavailable")
        self.assertIn("usage limit", error["error"])
        self.assertNotIn("Skill descriptions", error["error"])

    def test_other_failures_show_host_text_without_reason(self):
        body = FAKE_CODEX_LIMIT.replace("You've hit your usage limit. Try again in 3 hours.", "model crashed")
        error = json.loads(self.launch_research(self.fake_codex(body)).stderr)
        self.assertNotIn("reason", error)
        self.assertIn("model crashed", error["error"])

    def test_profile_model_is_recorded_when_host_omits_it(self):
        from loop_workers import launch
        body = 'import json,sys\nsys.stdin.read()\nprint(json.dumps({"type":"thread.started","thread_id":"t-9"}))\n'
        env = self.fake_codex(body)
        with mock.patch.dict(os.environ, env):
            record = launch("codex", self.root if hasattr(self, "root") else Path(self.temp.name), "p", Path(self.temp.name) / "w", extra_args=["--model", "gpt-5.6-sol"])
        self.assertEqual((record["model"], record["model_source"]), ("gpt-5.6-sol", "requested"))

    def test_review_log_template_exists(self):
        from test_v03 import TEMPLATES
        self.assertIn("Reviewer value:", (TEMPLATES / "review-log.md").read_text())


FAKE_CLI_NO_RESUME = r'''
import json, os, sys
from pathlib import Path
prompt = sys.stdin.read()
if "--resume" in sys.argv:
    print("No conversation found with session ID", file=sys.stderr)
    sys.exit(1)
Path(os.environ["LOOP_FAKE_PROMPT_OUT"]).write_text(prompt)
print(json.dumps({"session_id": "fake-" + os.urandom(4).hex(), "result": "ok", "modelUsage": {"m": {"outputTokens": 1}}}))
'''


class ResumeFallbackTests(Project):
    fake_claude = EvaluatorSandboxTests.fake_claude
    submitted = EvaluatorSandboxTests.submitted

    def test_failed_resume_keeps_supplied_text_with_the_full_packet(self):
        run = self.submitted()
        prompt = self.root / ".loop/prompt.md"
        prompt.write_text("review")
        out = Path(self.temp.name) / "prompt-seen.txt"
        env = {**self.fake_claude(), "LOOP_FAKE_PROMPT_OUT": str(out)}
        with mock.patch.dict(os.environ, env):
            self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", prompt)
            (Path(self.temp.name) / "fakebin" / "fake_claude.py").write_text(FAKE_CLI_NO_RESUME)
            prompt.write_text("review\n\nRun the recovery check first.\n")
            state = self.call("worker-launch", "--run", run["id"], "--role", "review", "--prompt", prompt)
        self.assertTrue(state["launched"]["fallback"])
        seen = out.read_text()
        self.assertIn("## Criteria", seen)
        self.assertIn("Run the recovery check first.", seen)
