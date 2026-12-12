import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from support import CLI, loop


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Loop Test")
        self.git("config", "user.email", "loop@example.invalid")
        (self.root / "app.py").write_text("print('hello')\n")
        self.git("add", "app.py")
        self.git("commit", "-m", "baseline")
        self.call("init", "--scope", "personal")
        self.profile_file = self.root / ".loop/profile.json"
        self.profile = json.loads(self.profile_file.read_text())
        self.brief = self.root / ".loop/features/task.md"
        self.brief.write_text("Compare claims from the supplied source bundle.\n")
        self.criteria = self.root / ".loop/features/criteria.json"
        self.criteria.write_text(json.dumps([{"id": "AC-1", "description": "Evidence supports the conclusion", "required": True}]))
        self.artifact = self.root / ".loop/features/result.md"
        self.artifact.write_text("Initial candidate\n")

    def git(self, *args, cwd=None):
        result = subprocess.run(["git", "-C", str(cwd or self.root), *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def call(self, *args, code=0):
        result = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), *map(str, args)], capture_output=True, text=True)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout if code != 2 else result.stderr)

    def start(self, mode="research", rounds=3, workspace=None):
        args = ["start", "--mode", mode, "--brief", self.brief, "--criteria", self.criteria, "--max-rounds", rounds]
        if workspace:
            args += ["--workspace", workspace]
        run = self.call(*args)
        self.run_id = run["id"]
        return run

    def begin(self, mode="research", code=0):
        args = ["round", "--run", self.run_id, "--author", "author-session"]
        if mode != "implementation":
            args += ["--artifact", self.artifact]
        return self.call(*args, code=code)

    def review(self, verdict="pass", kind="review", code=0):
        run = self.call("status", "--run", self.run_id)
        report = {"reviewer_id": f"{kind}-session", "independent": True, "artifact_digest": run["candidate_digest"], "verdict": verdict, "criteria": [{"id": "AC-1", "status": "pass" if verdict == "pass" else "not_checked", "evidence": ["Synthetic fixture evidence; source A and B compared" if verdict == "pass" else "Source conflict unresolved"]}], "findings": []}
        path = self.root / ".loop" / f"{kind}-input.json"
        path.write_text(json.dumps(report))
        return self.call("review", "--run", self.run_id, "--kind", kind, "--report", path, code=code)

    def configure_checks(self, integration=True):
        self.profile["checks"] = [{"id": "unit", "kind": "unit", "argv": [sys.executable, "-c", "assert 2 + 2 == 4"], "required": True}]
        if integration:
            self.profile["checks"].append({"id": "integration", "kind": "integration", "argv": [sys.executable, "app.py"], "required": True})
        self.profile_file.write_text(json.dumps(self.profile))

    def test_setup_is_local_and_non_destructive(self):
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse((self.root / ".gitignore").exists())
        original = self.profile_file.read_bytes()
        self.call("init", "--scope", "work", code=2)
        self.assertEqual(self.profile_file.read_bytes(), original)

    def test_partial_setup_files_are_preserved(self):
        self.profile_file.unlink()
        note = self.root / ".loop/profile.md"
        note.write_text("Important existing local guidance")
        self.call("init", "--scope", "personal", code=2)
        self.assertEqual(note.read_text(), "Important existing local guidance")
        self.assertFalse(self.profile_file.exists())

    def test_research_revision_and_early_completion(self):
        self.start()
        self.begin()
        self.review("revise")
        self.assertEqual(self.call("finish", "--run", self.run_id)["phase"], "needs_work")
        self.artifact.write_text("Revised conclusion with conflicting evidence represented\n")
        self.begin()
        self.review()
        ready = self.call("finish", "--run", self.run_id)
        self.assertEqual((ready["status"], ready["round"]), ("ready", 2))
        delivered = self.call("deliver", "--run", self.run_id, "--reference", str(self.artifact))
        self.assertEqual(delivered["status"], "completed")

    def test_changed_document_cannot_reuse_approval(self):
        self.start()
        self.begin()
        self.review()
        self.artifact.write_text("Changed after approval")
        self.call("finish", "--run", self.run_id, code=2)

    def test_changed_ready_candidate_cannot_be_delivered(self):
        self.start()
        self.begin()
        self.review()
        self.call("finish", "--run", self.run_id)
        self.artifact.write_text("changed")
        self.call("deliver", "--run", self.run_id, "--reference", "fake", code=2)

    def test_invalidation_revokes_approval_and_allows_next_round(self):
        self.start()
        self.begin()
        self.review()
        self.call("finish", "--run", self.run_id)
        self.call("invalidate", "--run", self.run_id, "--reason", "New evidence")
        self.call("finish", "--run", self.run_id, code=2)
        self.assertEqual(self.begin()["round"], 2)

    def test_three_round_budget_and_explicit_extension(self):
        self.start()
        for number in range(1, 4):
            self.assertEqual(self.begin()["round"], number)
            self.review("revise")
            state = self.call("finish", "--run", self.run_id)
        self.assertEqual(state["status"], "exhausted")
        self.begin(code=2)
        self.call("resume", "--run", self.run_id, "--reason", "continue", code=2)
        self.call("resume", "--run", self.run_id, "--reason", "User approved one extra round", "--extra-rounds", 1)
        self.assertEqual(self.begin()["round"], 4)

    def test_report_is_immutable(self):
        self.start()
        self.begin()
        self.review("revise")
        self.review("pass", code=2)

    def test_pause_is_persistent_across_processes(self):
        self.start()
        self.call("pause", "--run", self.run_id)
        self.begin(code=2)
        self.call("resume", "--run", self.run_id, "--reason", "User resumed")
        self.assertEqual(self.begin()["round"], 1)

    def test_missing_integration_gate_cannot_pass(self):
        self.configure_checks(integration=False)
        result = self.call("baseline", code=1)
        self.assertIn("integration", result["missing_required_kinds"])

    def test_agentic_project_requires_behavior_evaluation(self):
        self.profile["agentic"]["enabled"] = True
        self.profile_file.write_text(json.dumps(self.profile))
        self.call("validate", code=2)
        self.profile["gate_policy"]["agent_eval"] = {"required": True}
        self.profile_file.write_text(json.dumps(self.profile))
        self.assertIn("agent_eval", self.call("baseline", code=1)["missing_required_kinds"])

    def test_implementation_needs_gate_acceptance_and_review(self):
        self.configure_checks()
        self.start("implementation")
        self.begin("implementation")
        self.review()
        self.assertEqual(self.call("finish", "--run", self.run_id)["status"], "active")
        self.call("check", "--run", self.run_id)
        self.assertEqual(self.call("finish", "--run", self.run_id)["status"], "active")
        self.review(kind="acceptance")
        self.assertEqual(self.call("finish", "--run", self.run_id)["status"], "ready")

    def test_profile_snapshot_cannot_be_weakened_mid_run(self):
        self.configure_checks()
        self.profile["checks"][1]["argv"] = [sys.executable, "-c", "raise SystemExit(7)"]
        self.profile_file.write_text(json.dumps(self.profile))
        self.start("implementation")
        self.configure_checks()
        self.begin("implementation")
        result = self.call("check", "--run", self.run_id, code=1)
        self.assertEqual(result["checks"][1]["exit_code"], 7)

    def test_command_timeout_and_missing_program_fail_gate(self):
        self.configure_checks()
        self.profile["checks"][0].update(argv=[sys.executable, "-c", "import time; time.sleep(30)"], timeout_seconds=1)
        self.profile["checks"][1]["argv"] = ["/no/such/agent-loop-test-program"]
        self.profile_file.write_text(json.dumps(self.profile))
        result = self.call("baseline", code=1)
        self.assertTrue(all(c["status"] == "not_checked" for c in result["checks"]))

    def test_cwd_cannot_escape_project(self):
        self.configure_checks()
        self.profile["checks"][0]["cwd"] = ".."
        self.profile_file.write_text(json.dumps(self.profile))
        self.call("baseline", code=2)

    def test_worktree_uses_canonical_state_and_real_candidate(self):
        self.configure_checks()
        worktree = Path(self.temp.name) / "feature"
        self.git("worktree", "add", "-b", "feature", str(worktree))
        self.start("implementation", workspace=worktree)
        self.begin("implementation")
        self.assertEqual(self.call("check", "--run", self.run_id)["status"], "pass")
        (worktree / "app.py").write_text("print('changed')\n")
        self.call("check", "--run", self.run_id, code=2)

    def test_other_repository_cannot_be_workspace(self):
        other = Path(self.temp.name) / "other"
        other.mkdir()
        self.git("init", cwd=other)
        self.call("start", "--mode", "research", "--brief", self.brief, "--criteria", self.criteria, "--workspace", other, code=2)

    def test_plain_research_folder_needs_no_fake_tests(self):
        self.root = Path(self.temp.name) / "notes"
        self.root.mkdir()
        self.call("init", "--scope", "university")
        path = self.root / ".loop/profile.json"
        profile = json.loads(path.read_text())
        for policy in profile["gate_policy"].values():
            policy.update(required=False, reason="Research-only workspace")
        path.write_text(json.dumps(profile))
        self.assertEqual(self.call("baseline")["status"], "not_applicable")

    def test_project_lock_prevents_concurrent_mutation(self):
        with loop.locked(self.root / ".loop"):
            self.call("validate", code=2)
