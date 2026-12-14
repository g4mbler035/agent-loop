"""v0.4: TOML config, feature lifecycle, checkpoint, final review, follow-ups,
accepted delivery, red gates, packets, normalization, ref guard, token budget."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

from support import CLI, profile_path
from test_v03 import Project, TEMPLATES
import loop_core
from loop_config import toml_dumps


class Feature(Project):
    def feature(self, name="hello", criteria=("Prints hello",), max_rounds=None, gates=True):
        self.init(gates=gates)
        folder = self.root / ".loop/features" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "spec.md").write_text("# Hello\nSay hello.\n")
        config = {"criteria": [{"id": f"AC-{i}", "description": c, "required": True} for i, c in enumerate(criteria, 1)]}
        if max_rounds:
            config["max_rounds"] = max_rounds
        (folder / "feature.toml").write_text(toml_dumps(config))
        made = self.call("worktree", "--feature", name, "--base", "main")
        run = self.call("start", "--mode", "implementation", "--feature", name, "--workspace", made["worktree"], "--author-host", "claude")
        return name, Path(made["worktree"]), run

    def commit(self, worktree, text="print('changed')\n", name="app.py"):
        (worktree / name).write_text(text)
        subprocess.run(["git", "-C", str(worktree), "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(worktree), "commit", "-qm", "change"], check=True, capture_output=True)

    def code_review(self, run, reviewer, findings=(), verdict=None):
        failing = {f["fails"] for f in findings if f["severity"] == "blocking"}
        rubric = [{"id": i, "status": "fail" if i in failing else "pass", "evidence": ["read"]} for i in ("correctness", "architecture", "test_quality")]
        return json.dumps({"reviewer_id": reviewer, "artifact_digest": run["candidate_digest"], "verdict": verdict or ("revise" if failing else "pass"),
                           "rubric": rubric, "findings": list(findings)})

    def acceptance(self, run, checker="checker"):
        return json.dumps({"reviewer_id": checker, "artifact_digest": run["candidate_digest"], "verdict": "pass", "round": run["round"],
                           "criteria": [{"id": c["id"], "status": "pass", "evidence": ["observed"]} for c in run["criteria"]], "findings": []})

    def finding(self, ident, files=("app.py",), **extra):
        return {"id": ident, "severity": "blocking", "fails": "correctness", "files": list(files), "question": "q", "evidence": "e",
                "requested_change": f"fix {ident}", "resolution_condition": "test passes", **extra}

    def round(self, name, worktree, reviewer, findings=(), text=None, checker="checker"):
        if text:
            self.commit(worktree, text)
        run = self.call("submit", "--feature", name)
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run, checker))
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, reviewer, findings))
        return self.call("finish", "--feature", name)


class ConfigTests(Project):
    def test_init_writes_toml_with_detected_base_and_sources(self):
        made = self.call("init", "--scope", "personal")
        self.assertEqual(made["base_branch"], "main")
        config = tomllib.loads((self.root / ".loop/config.toml").read_text())
        self.assertEqual(config["base_branch"], "main")
        self.assertIn("# agent-loop project config", (self.root / ".loop/config.toml").read_text())
        home = Path(os.environ["AGENT_LOOP_HOME"])
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.toml").write_text("max_red_gates = 5\n")
        settings = self.call("settings")["settings"]
        self.assertEqual(settings["max_red_gates"], {"value": 5, "from": "global"})
        self.assertEqual(settings["default_max_rounds"]["from"], "built-in")

    def test_wrong_type_is_rejected(self):
        self.call("init", "--scope", "personal")
        path = self.root / ".loop/config.toml"
        path.write_text(path.read_text().replace('scope = "personal"', "scope = false"))
        self.assertIn("scope", self.call("validate", code=2)["error"])

    def test_convert_moves_a_03_project(self):
        state = self.root / ".loop"
        (state / "features/old").mkdir(parents=True)
        profile = tomllib.loads((TEMPLATES / "config.toml").read_text())
        profile["project_id"] = "p1"
        (state / "profile.json").write_text(json.dumps(profile))
        (state / "profile.md").write_text("Domain notes\n")
        (state / "test-recipe.md").write_text("Recipe\n")
        (state / "features/old/brief.md").write_text("# Old\n")
        (state / "features/old/criteria.json").write_text(json.dumps([{"id": "AC-1", "description": "d"}]))
        self.assertEqual(self.call("validate", code=2)["reason"], "legacy_layout")
        done = self.call("convert")
        self.assertIn("config.toml", done["converted"])
        config = tomllib.loads((state / "config.toml").read_text())
        self.assertEqual((config["project_id"], config["context"]["notes"], config["recipe"]["notes"]), ("p1", "Domain notes\n", "Recipe\n"))
        self.assertTrue((state / "features/old/spec.md").exists())
        self.assertEqual(tomllib.loads((state / "features/old/feature.toml").read_text())["criteria"][0]["id"], "AC-1")
        self.assertTrue((state / "backup-0.3/profile.json").exists())
        self.call("validate")


class LifecycleTests(Feature):
    def test_feature_run_lives_in_the_feature_folder(self):
        name, worktree, run = self.feature()
        self.assertEqual(worktree.resolve(), (self.root / ".loop/worktrees/hello").resolve())
        self.assertTrue((self.root / ".loop/features/hello/run/state.json").exists())
        self.assertTrue((self.root / ".loop/features/hello/run/spec.md").exists())
        self.assertEqual((run["feature"], run["branch"]), ("hello", "hello"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.call("worktree", "--feature", name, code=2)
        self.call("start", "--mode", "implementation", "--feature", name, "--workspace", worktree, code=2)
        again = self.call("start", "--mode", "implementation", "--feature", name, "--workspace", worktree, "--replace")
        self.assertTrue((self.root / ".loop/features/hello/history/run-1/state.json").exists())
        self.assertIn("history", again["previous_run"])

    def test_cancel_deletes_worktree_run_and_branch_but_keeps_the_spec(self):
        name, worktree, run = self.feature()
        self.commit(worktree)
        done = self.call("cancel", "--feature", name, "--reason", "User: drop it")
        self.assertEqual(done["branch_deleted"], "hello")
        self.assertFalse(worktree.exists())
        self.assertFalse((self.root / ".loop/features/hello/run").exists())
        self.assertEqual(done["kept_files"], ["feature.toml", "spec.md"])
        self.assertNotIn("hello", self.git("branch"))

    def test_sweep_cleans_merged_and_keeps_open(self):
        name, worktree, run = self.feature()
        self.commit(worktree)
        head = subprocess.run(["git", "-C", str(worktree), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        info = Path(self.temp.name) / "prs.json"
        info.write_text(json.dumps({"hello": {"state": "OPEN", "headRefOid": head, "url": "u"}}))
        with_env = {**os.environ, "AGENT_LOOP_PR_INFO": str(info)}
        sweep = lambda: json.loads(subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "sweep"], capture_output=True, text=True, env=with_env).stdout)
        self.assertIn("kept: PR open", sweep()["swept"][0]["action"])
        info.write_text(json.dumps({"hello": {"state": "MERGED", "headRefOid": head, "url": "u"}}))
        action = sweep()["swept"][0]["action"]
        self.assertIn("worktree removed", action)
        self.assertIn("local branch deleted", action)
        self.assertFalse(worktree.exists())
        self.assertTrue((self.root / ".loop/features/hello/run/state.json").exists())


class RoundTests(Feature):
    def test_same_reviewer_continues_and_final_review_needs_a_new_one(self):
        name, worktree, run = self.feature()
        done = self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="print('v1')\n")
        self.assertEqual((done["status"], done["spent"]), ("active", 1))
        done = self.round(name, worktree, "rev-1", text="print('v2')\n")
        self.assertEqual((done["status"], done["phase"]), ("active", "final_review"))
        run = self.call("status", "--feature", name)
        self.assertIn("has not reviewed", self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-1"), code=2)["error"])
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-final"))
        self.assertEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_failed_final_review_reviewer_continues_without_another_final(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="print('v1')\n")
        self.round(name, worktree, "rev-1", text="print('v2')\n")
        run = self.call("status", "--feature", name)
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-final", [self.finding("F-1", files=("other.py",))]))
        done = self.call("finish", "--feature", name)
        self.assertEqual((done["spent"], done["sessions"]["review"]), (2, "rev-final"))
        done = self.round(name, worktree, "rev-final", text="print('v3')\n")
        self.assertEqual(done["status"], "ready")

    def test_round_one_pass_is_ready(self):
        name, worktree, run = self.feature()
        self.assertEqual(self.round(name, worktree, "rev-1", text="print('v1')\n")["status"], "ready")

    def test_red_gate_spends_no_round_and_blocks_after_the_limit(self):
        name, worktree, run = self.feature()
        self.commit(worktree, "raise SystemExit(1)\n")
        for attempt in range(3):
            submitted = self.call("submit", "--feature", name, code=1)
            self.assertEqual(submitted["spent"], 0)
            if attempt < 2:
                self.commit(worktree, f"raise SystemExit({attempt + 2})\n")
        self.assertEqual(submitted["status"], "blocked")
        self.assertEqual(submitted["blocks"][-1]["reason"], "red_gate")

    def test_feature_max_rounds_is_used(self):
        name, worktree, run = self.feature(max_rounds=7)
        self.assertEqual(run["max_rounds"], 7)


class CheckpointTests(Feature):
    def test_design_concern_stops_the_run(self):
        name, worktree, run = self.feature()
        done = self.round(name, worktree, "rev-1", [self.finding("R1-1", design_concern="The cache shape contradicts decision 2")], text="v1 = 1\n")
        self.assertEqual(done["status"], "checkpoint")
        self.assertEqual(done["checkpoint"]["trigger"], "design_concern")
        back = self.call("checkpoint", "--feature", name, "--choice", "redesign", "--reason", "User: use a list", "--extra-rounds", "2")
        self.assertEqual((back["status"], back["max_rounds"], back["sessions"].get("review")), ("active", 5, None))

    def test_new_finding_in_a_fixed_file_stops_but_an_open_one_does_not(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="v = 1\n")
        done = self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="v = 2\n")
        self.assertEqual(done["status"], "active")  # Same finding still open: an author problem.
        done = self.round(name, worktree, "rev-1", [self.finding("R3-1")], text="v = 3\n")
        self.assertEqual((done["status"], done["checkpoint"]["trigger"]), ("checkpoint", "reopened_area"))
        self.call("checkpoint", "--feature", name, "--choice", "continue", "--reason", "User: keep going")
        done = self.round(name, worktree, "rev-1", [self.finding("R4-1")], text="v = 4\n")
        self.assertEqual(done["status"], "active")  # Suppressed for one round.


class FollowUpTests(Feature):
    def test_defer_is_user_only_and_lets_the_round_pass(self):
        name, worktree, run = self.feature()
        self.round(name, worktree, "rev-1", [self.finding("R1-1", follow_up={"reason": "separate concern"})], text="v = 1\n")
        self.assertIn("criteria cannot be deferred", self.call("defer", "--feature", name, "--finding", "AC-1", "--reason", "x", code=2)["error"])
        self.call("defer", "--feature", name, "--finding", "R1-1", "--reason", "User: later")
        done = self.call("finish", "--feature", name)
        self.assertEqual(done["phase"], "final_review")
        self.assertIn("deferred by user (follow-ups): R1-1", done["completion"]["notes"])

    def test_accept_needs_green_gate_and_records_open_findings(self):
        name, worktree, run = self.feature(max_rounds=1)
        done = self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="v = 1\n")
        self.assertEqual(done["status"], "exhausted")
        accepted = self.call("accept", "--feature", name, "--reason", "User: good enough")
        self.assertEqual(accepted["status"], "accepted_by_user")
        self.assertEqual(accepted["pr_first_line"], "Accepted by the user with 1 open findings.")


class PacketTests(Feature):
    def test_packets_are_full_first_and_delta_later(self):
        name, worktree, run = self.feature()
        self.commit(worktree, "v = 1\n")
        self.call("submit", "--feature", name)
        first = self.call("round-packet", "--feature", name, "--role", "review")
        text = Path(first["packet"]).read_text()
        self.assertEqual(first["kind"], "first")
        self.assertIn("## Spec", text)
        self.assertIn("Report schema", text)
        run = self.call("status", "--feature", name)
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run))
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-1", [self.finding("R1-1")]))
        self.call("finish", "--feature", name)
        self.commit(worktree, "v = 2\n")
        self.call("submit", "--feature", name)
        later = self.call("round-packet", "--feature", name, "--role", "review")
        text = Path(later["packet"]).read_text()
        self.assertEqual(later["kind"], "continued")
        self.assertNotIn("## Spec", text)
        self.assertIn("R1-1", text)
        self.assertIn("fix range", text)
        self.assertLess(later["bytes"], first["bytes"])

    def test_decision_file_is_all_or_nothing(self):
        name, worktree, run = self.feature()
        bad = Path(self.temp.name) / "d.json"
        bad.write_text(json.dumps([{"owner": "user", "decision": "a", "basis": "b"}, {"owner": "x", "decision": "c", "basis": "d"}]))
        self.call("decision", "--feature", name, "--file", bad, code=2)
        good = Path(self.temp.name) / "d.toml"
        good.write_text('[[decision]]\nowner = "user"\ndecision = "a"\nbasis = "b"\n[[decision]]\nowner = "agent"\ndecision = "c"\nbasis = "d"\n')
        self.assertEqual(len(self.call("decision", "--feature", name, "--file", good)["decisions"]), 2)


class ReviewInputTests(Feature):
    def test_normalize_extracts_maps_and_fails_closed(self):
        name, worktree, run = self.feature()
        self.commit(worktree, "v = 1\n")
        run = self.call("submit", "--feature", name)
        report = json.loads(self.code_review(run, "rev-1", [self.finding("")]))
        report["findings"][0]["severity"] = "weird"
        prose = "Here is my review:\n```json\n" + json.dumps(report) + "\n```\n"
        self.call("review", "--feature", name, "--report", "-", stdin=prose, code=2)
        out = self.call("review", "--feature", name, "--report", "-", "--normalize", stdin=prose)
        self.assertEqual(out["verdict"], "revise")
        self.assertTrue(any("unknown: fail closed" in c for c in out["normalized"]))
        self.assertTrue(out["blocking"][0].startswith("R1-1"))

    def test_declared_host_is_marked(self):
        name, worktree, run = self.feature()
        self.commit(worktree, "v = 1\n")
        run = self.call("submit", "--feature", name)
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run))
        self.call("review", "--feature", name, "--report", "-", "--host", "codex", stdin=self.code_review(run, "rev-1"))
        notes = self.call("finish", "--feature", name)["completion"]["notes"]
        self.assertIn("cross-harness (declared): claude author, codex reviewer", notes)

    def test_short_output_by_default(self):
        name, worktree, run = self.feature()
        result = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "status", "--feature", name], capture_output=True, text=True)
        full = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "--full", "status", "--feature", name], capture_output=True, text=True)
        self.assertLess(len(result.stdout) * 3, len(full.stdout))
        self.assertEqual(set(json.loads(result.stdout)) - {"next", "warning"}, {"run", "feature", "status", "phase", "round", "rounds_spent"})


class GuardTests(Feature):
    def test_ref_guard_ignores_listed_namespaces_only(self):
        self.init()
        from loopctl import repository_refs
        self.git("update-ref", "refs/t3/x", "HEAD")
        self.git("update-ref", "refs/replace/abc", "HEAD")
        refs = repository_refs(self.root, ["refs/t3/*"])
        self.assertNotIn("refs/t3/x", refs)
        self.assertIn("refs/replace/abc", refs)

    def test_created_by_run_and_changed_only(self):
        path, profile = self.init()
        profile["checks"].append({"id": "new", "kind": "unit", "argv": [sys.executable, "tests_new.py"], "created_by_run": True})
        profile["checks"].append({"id": "lint", "kind": "lint", "argv": [sys.executable, "-c", "import sys; assert sys.argv[1:] == ['app.py'], sys.argv", "{files}"], "changed_only": True})
        path.write_text(json.dumps(profile))
        baseline = self.call("baseline")
        statuses = {c["id"]: c["status"] for c in baseline["checks"]}
        self.assertEqual((statuses["new"], statuses["lint"], baseline["status"]), ("pending", "not_applicable", "pass"))
        profile["checks"][-1]["kind"] = "unit"
        from loop_schema import validate_profile
        with self.assertRaises(loop_core.LoopError):
            validate_profile({**profile, "checks": [profile["checks"][-1]]})


class StateTests(Project):
    def test_format_is_two(self):
        self.assertEqual((loop_core.VERSION, loop_core.STATE_FORMAT), ("0.4.0", 2))


class ReviewRegressionTests(Feature):
    """PR #7 review: each test reproduces one finding."""

    def to_final(self, name, worktree, max_rounds=None):
        self.round(name, worktree, "rev-1", [self.finding("R1-1", follow_up={"reason": "later"})], text="v = 1\n")
        self.round(name, worktree, "rev-1", text="v = 2\n")
        return self.call("status", "--feature", name)

    def test_repeated_finish_keeps_a_failed_final_review(self):
        name, worktree, run = self.feature(max_rounds=5)
        run = self.to_final(name, worktree)
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-final", [self.finding("F-1", files=("other.py",))]))
        self.assertEqual(self.call("finish", "--feature", name)["phase"], "needs_work")
        again = self.call("finish", "--feature", name)
        self.assertNotEqual(again["status"], "ready")
        self.assertEqual(again["spent"], 2)

    def test_unchecked_review_is_not_a_pass(self):
        name, worktree, run = self.feature()
        self.commit(worktree, "v = 1\n")
        run = self.call("submit", "--feature", name)
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run))
        report = json.loads(self.code_review(run, "rev-1", verdict="revise"))
        for item in report["rubric"]:
            item["status"] = "not_checked"
        self.call("review", "--feature", name, "--report", "-", stdin=json.dumps(report))
        self.assertNotEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_deferring_one_finding_cannot_clear_a_final_finding_with_the_same_id(self):
        name, worktree, run = self.feature(max_rounds=5)
        run = self.to_final(name, worktree)
        stolen = self.code_review(run, "rev-final", [self.finding("R1-1", files=("data.py",))])
        self.assertIn("already used", self.call("review", "--feature", name, "--report", "-", stdin=stolen, code=2)["error"])
        out = self.call("review", "--feature", name, "--report", "-", "--normalize", stdin=stolen)
        self.assertRegex(out["blocking"][0], r"^F\d+-1 ")
        self.call("defer", "--feature", name, "--finding", "R1-1", "--reason", "User: later")
        self.assertNotEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_cancel_leaves_a_worktree_it_did_not_create(self):
        self.init()
        folder = self.root / ".loop/features/hello"
        folder.mkdir(parents=True)
        (folder / "spec.md").write_text("# Hello\n")
        (folder / "feature.toml").write_text(toml_dumps({"criteria": [{"id": "AC-1", "description": "d", "required": True}]}))
        other = Path(self.temp.name) / "mine"
        self.git("worktree", "add", "-q", "-b", "mine", str(other))
        (other / "notes.txt").write_text("uncommitted")
        self.call("start", "--mode", "implementation", "--feature", "hello", "--workspace", other, "--author-host", "claude")
        done = self.call("cancel", "--feature", "hello", "--reason", "User: drop")
        self.assertIn("not created", done["kept"])
        self.assertTrue((other / "notes.txt").exists())
        self.assertIn("mine", self.git("branch"))

    def test_cancel_removes_only_its_own_scratch(self):
        name, worktree, run = self.feature()
        neighbour = self.root / ".loop/worktrees/.scratch/hello-api-review"
        neighbour.mkdir(parents=True)
        self.call("cancel", "--feature", name, "--reason", "User: drop")
        self.assertTrue(neighbour.exists())

    def test_keep_remote_cancels_a_published_feature(self):
        name, worktree, run = self.feature()
        origin = Path(self.temp.name) / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
        self.git("remote", "add", "origin", str(origin))
        self.commit(worktree)
        subprocess.run(["git", "-C", str(worktree), "push", "-q", "origin", "hello"], check=True, capture_output=True)
        self.assertEqual(self.call("cancel", "--feature", name, "--reason", "User: drop", code=2)["reason"], "published")
        self.assertEqual(self.call("cancel", "--feature", name, "--reason", "User: drop", "--keep-remote")["branch_deleted"], "hello")
        self.assertIn("hello", subprocess.run(["git", "-C", str(origin), "branch"], capture_output=True, text=True).stdout)

    def test_convert_refuses_to_overwrite_newer_files(self):
        state = self.root / ".loop"
        (state / "features/x").mkdir(parents=True)
        (state / "profile.json").write_text(json.dumps({**tomllib.loads((TEMPLATES / "config.toml").read_text()), "project_id": "p"}))
        (state / "features/x/brief.md").write_text("old")
        (state / "features/x/spec.md").write_text("new")
        self.assertEqual(self.call("convert", code=2)["reason"], "convert_conflict")
        self.assertEqual((state / "features/x/spec.md").read_text(), "new")
        self.assertTrue((state / "profile.json").exists())

    def test_accept_counts_open_findings_of_a_blocked_round(self):
        name, worktree, run = self.feature()
        self.commit(worktree, "v = 1\n")
        run = self.call("submit", "--feature", name)
        blocked = json.loads(self.acceptance(run))
        blocked["verdict"] = "blocked"
        blocked["criteria"][0].update(status="not_checked", evidence=["no browser"])
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=json.dumps(blocked))
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-1", [self.finding("R1-1")]))
        self.assertEqual(self.call("finish", "--feature", name)["status"], "blocked")
        accepted = self.call("accept", "--feature", name, "--reason", "User: ship it")
        self.assertEqual(accepted["pr_first_line"], "Accepted by the user with 2 open findings.")

    def test_resumed_builder_gets_the_redesign(self):
        name, worktree, run = self.feature()
        self.round(name, worktree, "rev-1", [self.finding("R1-1", design_concern="contradicts decision 2")], text="v = 1\n")
        self.call("round-packet", "--feature", name, "--role", "author")
        path = self.root / ".loop/features/hello/run/state.json"
        state = json.loads(path.read_text())
        state["sessions"]["author"] = "builder-1"
        path.write_text(json.dumps(state))
        self.call("checkpoint", "--feature", name, "--choice", "redesign", "--reason", "User: store a list")
        packet = self.call("round-packet", "--feature", name, "--role", "author")
        self.assertEqual(packet["kind"], "continued")
        self.assertIn("User: store a list", Path(packet["packet"]).read_text())

    def test_fix_range_starts_at_the_last_evaluated_candidate(self):
        name, worktree, run = self.feature()
        first = self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="v = 1\n")
        evaluated = self.call("status", "--feature", name)["candidate_digest"]
        self.commit(worktree, "raise SystemExit(1)\n")
        self.call("submit", "--feature", name, code=1)
        self.commit(worktree, "v = 3\n")
        self.call("submit", "--feature", name)
        text = Path(self.call("round-packet", "--feature", name, "--role", "review")["packet"]).read_text()
        self.assertIn(f"fix range: {evaluated}..", text)


class ReReviewRegressionTests(Feature):
    """PR #7 second review."""
    to_final = ReviewRegressionTests.to_final

    def reject_final(self, name, worktree):
        run = self.to_final(name, worktree)
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-final", [self.finding("F-1", files=("other.py",))]))
        self.call("finish", "--feature", name)

    def test_an_unchanged_rejected_commit_cannot_be_resubmitted(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.reject_final(name, worktree)
        self.assertIn("rejected this commit", self.call("submit", "--feature", name, code=2)["error"])
        self.call("defer", "--feature", name, "--finding", "F-1", "--reason", "User: later")
        self.assertEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_normalized_ids_never_collide(self):
        name, worktree, run = self.feature(max_rounds=5)
        run = self.to_final(name, worktree)
        report = self.code_review(run, "rev-final", [self.finding("R1-1", files=("a.py",)), self.finding("F3-1", files=("b.py",)), self.finding("F3-1", files=("c.py",))])
        out = self.call("review", "--feature", name, "--report", "-", "--normalize", stdin=report)
        ids = [line.split(" ")[0] for line in out["blocking"]]
        self.assertEqual(len(set(ids)), 3, ids)
        self.call("defer", "--feature", name, "--finding", ids[0], "--reason", "User: later")
        self.assertNotEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_cancel_keeps_a_recreated_checkout(self):
        name, worktree, run = self.feature()
        self.git("worktree", "remove", "--force", str(worktree))
        self.git("branch", "-D", "hello")
        self.git("worktree", "add", "-q", "-b", "hello", str(worktree))
        (worktree / "mine.txt").write_text("uncommitted")
        self.assertIn("recreated", self.call("cancel", "--feature", name, "--reason", "User: drop")["kept"])
        self.assertTrue((worktree / "mine.txt").exists())
        self.assertIn("hello", self.git("branch"))

    def test_sweep_keeps_a_branch_checked_out_elsewhere(self):
        name, worktree, run = self.feature()
        self.commit(worktree)
        head = subprocess.run(["git", "-C", str(worktree), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.git("worktree", "add", "-q", "--force", str(Path(self.temp.name) / "second"), "hello")
        info = Path(self.temp.name) / "prs.json"
        info.write_text(json.dumps({"hello": {"state": "MERGED", "headRefOid": head, "url": "u"}}))
        out = subprocess.run([sys.executable, str(CLI), "--project", str(self.root), "sweep"], capture_output=True, text=True,
                             env={**os.environ, "AGENT_LOOP_PR_INFO": str(info)})
        self.assertIn("checked out in", json.loads(out.stdout)["swept"][0]["action"])
        self.assertIn("hello", self.git("branch"))

    def test_every_author_packet_render_keeps_the_redesign(self):
        name, worktree, run = self.feature()
        self.round(name, worktree, "rev-1", [self.finding("R1-1", design_concern="contradicts decision 2")], text="v = 1\n")
        path = self.root / ".loop/features/hello/run/state.json"
        state = json.loads(path.read_text())
        state["sessions"]["author"] = "builder-1"
        path.write_text(json.dumps(state))
        self.call("checkpoint", "--feature", name, "--choice", "redesign", "--reason", "User: store a list")
        for _ in range(2):
            packet = self.call("round-packet", "--feature", name, "--role", "author")
            self.assertIn("User: store a list", Path(packet["packet"]).read_text())

    def test_finish_while_waiting_for_the_final_review(self):
        name, worktree, run = self.feature(max_rounds=5)
        run = self.to_final(name, worktree)
        self.assertEqual(self.call("finish", "--feature", name)["phase"], "awaiting_evidence")
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-final"))
        self.assertEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_convert_refuses_to_overwrite_the_global_backup(self):
        home = Path(os.environ["AGENT_LOOP_HOME"])
        home.mkdir(parents=True, exist_ok=True)
        (home / "defaults.json").write_text("{}")
        (home / "defaults.json.bak").write_text("old")
        self.assertEqual(self.call("convert", code=2)["reason"], "convert_conflict")
        self.assertEqual((home / "defaults.json.bak").read_text(), "old")


class ThirdReviewRegressionTests(Feature):
    """PR #7 third review."""
    to_final = ReviewRegressionTests.to_final

    def test_unchecked_final_review_rejects_the_commit(self):
        name, worktree, run = self.feature(max_rounds=5)
        run = self.to_final(name, worktree)
        report = json.loads(self.code_review(run, "rev-final", verdict="revise"))
        report["rubric"][0]["status"] = "not_checked"
        self.call("review", "--feature", name, "--report", "-", stdin=json.dumps(report))
        self.call("finish", "--feature", name)
        self.assertIn("final verdict", self.call("submit", "--feature", name, code=2)["error"])

    def test_a_deferral_does_not_cover_a_new_issue_under_the_same_id(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.round(name, worktree, "rev-1", [self.finding("R1-1", follow_up={"reason": "later"}), self.finding("R1-2")], text="v = 1\n")
        self.call("defer", "--feature", name, "--finding", "R1-1", "--reason", "User: later")
        self.assertEqual(self.call("finish", "--feature", name)["phase"], "needs_work")
        self.commit(worktree, "v = 2\n")
        run = self.call("submit", "--feature", name)
        other = {**self.finding("R1-1"), "question": "Does save lose data?", "requested_change": "write atomically"}
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run))
        self.assertIn("different issue", self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-1", [other]), code=2)["error"])
        out = self.call("review", "--feature", name, "--report", "-", "--normalize", stdin=self.code_review(run, "rev-1", [other]))
        self.assertNotEqual(out["blocking"][0].split(" ")[0], "R1-1")
        self.assertNotEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_an_earlier_checker_is_not_a_fresh_final_reviewer(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.round(name, worktree, "rev-1", [self.finding("R1-1")], text="v = 1\n", checker="checker-1")
        self.round(name, worktree, "rev-1", text="v = 2\n", checker="checker-2")
        run = self.call("status", "--feature", name)
        self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "checker-1"), code=2)

    def test_failed_remote_delete_leaves_everything_for_a_retry(self):
        name, worktree, run = self.feature()
        origin = Path(self.temp.name) / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
        self.git("remote", "add", "origin", str(origin))
        self.commit(worktree)
        subprocess.run(["git", "-C", str(worktree), "push", "-q", "origin", "hello"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(origin), "config", "receive.denyDeletes", "true"], check=True)
        self.call("cancel", "--feature", name, "--reason", "User: drop", "--delete-remote", code=2)
        self.assertTrue(worktree.exists())
        subprocess.run(["git", "-C", str(origin), "config", "receive.denyDeletes", "false"], check=True)
        done = self.call("cancel", "--feature", name, "--reason", "User: drop", "--delete-remote")
        self.assertEqual(done["remote_deleted"], "hello")
        self.assertNotIn("hello", subprocess.run(["git", "-C", str(origin), "branch"], capture_output=True, text=True).stdout)


class FourthReviewRegressionTests(Feature):
    """PR #7 fourth review."""

    def test_a_deferral_does_not_cover_the_same_issue_in_another_file(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.round(name, worktree, "rev-1", [self.finding("R1-1", files=("metrics.py",), follow_up={"reason": "later"}), self.finding("R1-2")], text="v = 1\n")
        self.call("defer", "--feature", name, "--finding", "R1-1", "--reason", "User: later")
        self.assertEqual(self.call("finish", "--feature", name)["phase"], "needs_work")
        self.commit(worktree, "v = 2\n")
        run = self.call("submit", "--feature", name)
        moved = self.finding("R1-1", files=("invoices.py",))
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run))
        self.assertIn("different issue", self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-1", [moved]), code=2)["error"])
        self.call("review", "--feature", name, "--report", "-", "--normalize", stdin=self.code_review(run, "rev-1", [moved]))
        self.assertNotEqual(self.call("finish", "--feature", name)["status"], "ready")

    def test_fresh_launch_keeps_text_added_to_a_generated_delta(self):
        import loopctl
        delta = "# review packet: f, round 2 (continued)\nRole file: x\n\n## Changes\n- a"
        full = "# review packet: f, round 2 (first)\n## Criteria\n- AC-1"
        self.assertEqual(loopctl.fresh_prompt(delta + "\n", delta, full, "review"), full)
        edited = delta + "\n\nRun the recovery check first.\n"
        out = loopctl.fresh_prompt(edited, delta, full, "review")
        self.assertTrue(out.startswith(full))
        self.assertIn("Run the recovery check first.", out)
        self.assertEqual(loopctl.fresh_prompt("my own prompt", delta, full, "review"), "my own prompt")

    def test_a_deferral_does_not_cover_another_issue_in_the_same_file(self):
        name, worktree, run = self.feature(max_rounds=5)
        self.round(name, worktree, "rev-1", [self.finding("R1-1", files=("metrics.py",), evidence="metrics written twice", follow_up={"reason": "later"}), self.finding("R1-2")], text="v = 1\n")
        self.call("defer", "--feature", name, "--finding", "R1-1", "--reason", "User: later")
        self.assertEqual(self.call("finish", "--feature", name)["phase"], "needs_work")
        self.commit(worktree, "v = 2\n")
        run = self.call("submit", "--feature", name)
        other = self.finding("R1-1", files=("metrics.py",), evidence="customer charged twice", resolution_condition="one charge per order")
        self.call("review", "--feature", name, "--kind", "acceptance", "--report", "-", stdin=self.acceptance(run))
        self.assertIn("different issue", self.call("review", "--feature", name, "--report", "-", stdin=self.code_review(run, "rev-1", [other]), code=2)["error"])
        self.call("review", "--feature", name, "--report", "-", "--normalize", stdin=self.code_review(run, "rev-1", [other]))
        self.assertNotEqual(self.call("finish", "--feature", name)["status"], "ready")
