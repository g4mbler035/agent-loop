"""v0.3: lighter protocol, routing, delivery outside GitHub, state format, templates."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from support import CLI, ROOT, loop, profile_path
import loop_core
from loop_schema import validate_criteria, validate_profile, validate_review
from loop_tasks import plan
from loop_workers import launch_argv, parse_receipt

TEMPLATES = ROOT / "skills/loop-orchestrator/templates"


class Project(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        home = Path(self.temp.name) / "home"
        patcher = mock.patch.dict(os.environ, {"AGENT_LOOP_HOME": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "core.autocrlf", "false")
        self.git("config", "user.name", "Loop Test")
        self.git("config", "user.email", "loop@example.invalid")
        (self.root / "app.py").write_text("print('hello')\n")
        self.git("add", "app.py")
        self.git("commit", "-m", "baseline")

    def git(self, *args):
        result = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def call(self, *args, code=0, stdin=None):
        result = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "--full", *map(str, args)], capture_output=True, text=True, input=stdin, env=os.environ.copy())
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout if code != 2 else result.stderr)

    def init(self, visibility="local", gates=True):
        self.call("init", "--scope", "personal", "--visibility", visibility)
        path = profile_path(self.root)
        profile = json.loads(path.read_text())
        if gates:
            profile["checks"] = [{"id": "unit", "kind": "unit", "argv": [sys.executable, "-c", "pass"]},
                                 {"id": "integration", "kind": "integration", "argv": [sys.executable, "app.py"]}]
        path.write_text(json.dumps(profile))
        return path, profile

    def report(self, run, reviewer, kind="review"):
        code = run["mode"] == "implementation" and kind == "review"
        entries = [{"id": i, "status": "pass", "evidence": ["checked"]} for i in (("correctness", "architecture", "test_quality") if code else [c["id"] for c in run["criteria"]])]
        extra = {"round": run["round"]} if kind == "acceptance" else {}
        return json.dumps({"reviewer_id": reviewer, "artifact_digest": run["candidate_digest"], "verdict": "pass", "rubric" if code else "criteria": entries, "findings": [], **extra})


class LightProtocolTests(Project):
    def test_implementation_round_without_receipts_or_files(self):
        self.init()
        run = self.call("start", "--mode", "implementation", "--brief-text", "Say hello", "--criterion", "Prints hello", "--criterion", "AC-9: Exits zero")
        self.assertEqual([c["id"] for c in run["criteria"]], ["AC-1", "AC-9"])
        submitted = self.call("submit", "--run", run["id"])
        self.assertEqual(submitted["gate"]["status"], "pass")
        self.call("review", "--run", run["id"], "--kind", "acceptance", "--report", "-", stdin=self.report(submitted, "checker", "acceptance"))
        self.call("review", "--run", run["id"], "--report", "-", stdin=self.report(submitted, "reviewer"))
        self.assertEqual(self.call("finish", "--run", run["id"])["status"], "ready")

    def test_checker_and_reviewer_must_differ_without_receipts(self):
        self.init()
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y")
        submitted = self.call("submit", "--run", run["id"])
        self.call("review", "--run", run["id"], "--kind", "acceptance", "--report", "-", stdin=self.report(submitted, "same", "acceptance"))
        error = self.call("review", "--run", run["id"], "--report", "-", stdin=self.report(submitted, "same"), code=2)
        self.assertIn("distinct", error["error"])

    def test_design_feature_folder_starts_a_run(self):
        self.init()
        feature = self.root / ".loop/features/hello"
        feature.mkdir()
        (feature / "spec.md").write_text("# Hello\n")
        (feature / "feature.toml").write_text((TEMPLATES / "feature.toml").read_text())
        run = self.call("start", "--mode", "implementation", "--feature", feature)
        self.assertEqual(run["criteria"][0]["id"], "AC-1")
        empty = self.root / ".loop/features/empty"
        empty.mkdir()
        self.assertIn("feature.toml", self.call("start", "--mode", "implementation", "--feature", empty, code=2)["error"])

    def test_finish_names_blocking_findings(self):
        self.init(gates=False)
        path = profile_path(self.root)
        profile = json.loads(path.read_text())
        artifact = self.root / "notes.md"
        artifact.write_text("draft")
        run = self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "answered")
        submitted = self.call("submit", "--run", run["id"], "--artifact", artifact)
        report = json.loads(self.report(submitted, "r1"))
        report.update(verdict="revise", findings=[{"id": "R-1", "severity": "blocking", "fails": "AC-1", "question": "q", "evidence": "e", "requested_change": "Narrow the claim", "resolution_condition": "c"}])
        self.call("review", "--run", run["id"], "--report", "-", stdin=json.dumps(report))
        done = self.call("finish", "--run", run["id"])
        self.assertIn("review finding R-1: Narrow the claim", done["completion"]["blockers"])
        self.assertEqual(profile["checks"], [])


class StateFormatTests(Project):
    def run_file(self, **fields):
        if not (profile_path(self.root)).exists():
            self.init()
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y")
        path = self.root / ".loop/runs" / run["id"] / "state.json"
        state = json.loads(path.read_text())
        state.pop("state_format")
        state.update(fields)
        path.write_text(json.dumps(state))
        return run["id"]

    def test_package_bump_keeps_runs_usable(self):
        run_id = self.run_file(version="9.9.9", state_format=loop_core.STATE_FORMAT)
        self.call("pause", "--run", run_id)

    def test_unknown_format_is_refused_but_readable(self):
        run_id = self.run_file(version="0.1.0")
        self.call("pause", "--run", run_id, code=2)
        self.assertEqual(self.call("status", "--run", run_id)["id"], run_id)


class PrivacyTests(Project):
    def test_shared_mode_excludes_tasks_and_validate_repairs(self):
        self.init(visibility="shared")
        exclude = self.root / ".git/info/exclude"
        self.assertIn("/.loop/tasks/", exclude.read_text())
        exclude.write_text("")
        self.assertIn("/.loop/tasks/", self.call("validate")["excludes_added"])

    def test_plan_paths_relative_and_absolute_refused_when_shared(self):
        tasks = json.loads((TEMPLATES / "plan.json").read_text())
        result = plan(tasks, base=self.root)
        self.assertEqual(result["resolved_projects"]["ui"], str(self.root.resolve()))
        tasks["tasks"][0]["project"] = str(self.root)
        with self.assertRaisesRegex(ValueError, "relative"):
            plan(tasks, base=self.root, allow_absolute=False)
        self.init(visibility="shared")
        source = self.root / "plan.json"
        source.write_text(json.dumps(tasks))
        self.call("feature-plan", "--input", source, code=2)


class DeliveryTests(Project):
    def ready(self, delivery="ready-pr"):
        path, profile = self.init()
        profile["delivery"]["implementation"] = delivery
        path.write_text(json.dumps(profile))
        run = self.call("start", "--mode", "implementation", "--brief-text", "x", "--criterion", "y")
        submitted = self.call("submit", "--run", run["id"])
        self.call("review", "--run", run["id"], "--kind", "acceptance", "--report", "-", stdin=self.report(submitted, "c", "acceptance"))
        self.call("review", "--run", run["id"], "--report", "-", stdin=self.report(submitted, "r"))
        self.call("finish", "--run", run["id"])
        return submitted

    def test_generic_forge_receipt(self):
        run = self.ready()
        receipt = self.root / ".loop/mr.json"
        data = {"url": "https://forge.example/mr/1", "open": True, "draft": True, "head_commit": run["candidate_digest"]}
        receipt.write_text(json.dumps(data))
        self.call("deliver", "--run", run["id"], "--reference", data["url"], "--receipt", receipt, code=2)
        data["draft"] = False
        receipt.write_text(json.dumps(data))
        self.assertEqual(self.call("deliver", "--run", run["id"], "--reference", data["url"], "--receipt", receipt)["status"], "completed")

    def test_branch_delivery_checks_head(self):
        run = self.ready("branch")
        self.call("deliver", "--run", run["id"], "--reference", "nope", code=2)
        self.assertEqual(self.call("deliver", "--run", run["id"], "--reference", "main")["status"], "completed")


class ResourceTests(Project):
    def test_builtin_path_verifier(self):
        self.init(gates=False)
        run = self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "a")
        name = "loop-" + run["id"] + "-scratch"
        (self.root / name).write_text("x")
        spec = self.root / ".loop/spec.json"
        spec.write_text(json.dumps({"name": name, "cleanup": [sys.executable, "-c", "import os,sys; os.remove(sys.argv[1])", str(self.root / name)], "verify_absent": "path"}))
        self.call("resource", "--run", run["id"], "--spec", spec)
        self.assertFalse(self.call("absent", "--kind", "path", "--name", name, code=1)["absent"])
        state = self.call("resource", "--run", run["id"], "--cleanup")
        self.assertEqual(state["resources"][name]["status"], "cleaned")


class RoutingTests(Project):
    def test_personal_defaults_and_profile_override(self):
        defaults = Path(os.environ["AGENT_LOOP_HOME"]) / "config.toml"
        defaults.parent.mkdir(parents=True)
        defaults.write_text('default_max_rounds = 4\n[review.routing]\nclaude = "codex"\ncopilot = "claude"\n')
        path, profile = self.init()
        settings = self.call("settings")["settings"]
        self.assertEqual((settings["default_max_rounds"]["value"], settings["review.routing.copilot"]["value"]), (4, "claude"))
        self.assertEqual(settings["default_max_rounds"]["from"], "global")
        profile["default_max_rounds"] = 2
        path.write_text(json.dumps(profile))
        self.assertEqual(self.call("start", "--mode", "research", "--brief-text", "q", "--criterion", "a")["max_rounds"], 2)

    def test_different_host_policy_uses_declared_author_host(self):
        run = {"mode": "research", "criteria": [{"id": "AC-1"}], "review_policy": {"require_different_host": True},
               "workers": {"rev": {"role": "review", "host": "claude"}}}
        candidate = {"author_id": "author", "author_host": "claude", "snapshot": {"digest": "d"}}
        report = {"reviewer_id": "rev", "artifact_digest": "d", "verdict": "pass", "criteria": [{"id": "AC-1", "status": "pass", "evidence": ["x"]}], "findings": []}
        with self.assertRaisesRegex(loop.LoopError, "Different-host"):
            validate_review(report, run, candidate)
        candidate["author_host"] = "codex"
        self.assertEqual(validate_review(report, run, candidate)["verdict"], "pass")

    def test_claude_reviewer_cannot_edit_and_model_is_read(self):
        argv = launch_argv("claude", Path("."), Path("."), "opus", "read", [])
        self.assertIn("--disallowedTools", argv)
        self.assertNotIn("acceptEdits", argv)
        receipt = json.dumps({"session_id": "s1", "result": "{}", "modelUsage": {"claude-opus-x": {}}})
        self.assertEqual(parse_receipt("claude", receipt), {"session_id": "s1", "model": "claude-opus-x"})


class TemplateTests(unittest.TestCase):
    def test_templates_match_validators(self):
        import tomllib
        validate_profile(tomllib.loads((TEMPLATES / "config.toml").read_text()))
        criteria = validate_criteria(json.loads((TEMPLATES / "criteria.json").read_text()))
        for name, mode, kind in (("review-report.json", "research", "review"), ("code-review-report.json", "implementation", "review"), ("acceptance-report.json", "implementation", "acceptance")):
            report = json.loads((TEMPLATES / name).read_text())
            candidate = {"author_id": "author", "snapshot": {"digest": report["artifact_digest"]}}
            validate_review(report, {"mode": mode, "criteria": criteria, "workers": {}, "round": 1}, candidate, kind)
        plan(json.loads((TEMPLATES / "plan.json").read_text()), base=ROOT)
        import tomllib
        for key in ("default_max_rounds", "review", "hosts"):
            self.assertIn(key, tomllib.loads((TEMPLATES / "global.toml").read_text()))
        criteria = tomllib.loads((TEMPLATES / "feature.toml").read_text())["criteria"]
        validate_criteria(criteria)

    def test_every_mode_has_a_valid_example(self):
        for mode in loop_core.MODES:
            folder = ROOT / "examples" / mode
            import tomllib
            self.assertTrue((folder / "spec.md").is_file(), mode)
            validate_criteria(tomllib.loads((folder / "feature.toml").read_text())["criteria"])

    def test_version_lives_in_one_place(self):
        for path in (ROOT / "scripts/install.py", ROOT / "skills/loop-orchestrator/scripts/loopctl.py"):
            self.assertNotIn(loop_core.VERSION, path.read_text(), path)
        self.assertIn(loop_core.VERSION, (ROOT / "CHANGELOG.md").read_text())
