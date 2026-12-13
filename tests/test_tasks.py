import unittest
from support import loop
from loop_tasks import normalize, plan
from loop_workers import parse_receipt


class TaskTests(unittest.TestCase):
    def test_tracker_exports_preserve_identity_and_content(self):
        gh = normalize("github", {"number": 7, "title": "Feature", "body": "Requirements", "url": "https://github.com/o/r/issues/7"})
        linear = normalize("linear", {"data": {"issue": {"identifier": "APP-7", "title": "Feature", "description": "Requirements", "url": "https://linear.app/example/issue/APP-7"}}})
        self.assertEqual(gh["source"]["id"], "7")
        self.assertEqual(linear["source"]["id"], "APP-7")
        self.assertEqual(gh["body"], linear["body"])
        self.assertEqual(normalize("text", "Title\nDetails")["body"], "Title\nDetails")

    def test_dependency_order_cycle_and_unblocking(self):
        from pathlib import Path
        tasks = [{"id": "ui", "project": str(Path.cwd()), "brief": "ui.md", "contract": "api.md", "depends_on": ["api"]}, {"id": "api", "project": str(Path.cwd()), "brief": "api-task.md", "contract": "api.md"}]
        self.assertEqual(plan({"tasks": tasks})["ready"], ["api"])
        tasks[1]["status"] = "accepted"
        self.assertEqual(plan({"tasks": tasks})["ready"], ["ui"])
        tasks[1]["depends_on"] = ["ui"]
        with self.assertRaisesRegex(ValueError, "cycle"):
            plan({"tasks": tasks})

    def test_host_receipts_do_not_invent_models(self):
        receipt = '{"type":"thread.started","thread_id":"real-id"}\n{"type":"turn.completed"}'
        self.assertEqual(parse_receipt("codex", receipt), {"session_id": "real-id", "model": None})
        with self.assertRaises(ValueError):
            parse_receipt("codex", receipt + '\n{"type":"thread.started","thread_id":"other"}')

    def test_different_model_policy_requires_observed_metadata(self):
        run = {"mode": "implementation", "review_policy": {"require_different_model": True}, "workers": {"a": {"role": "author", "requested_model": "model-a"}, "r": {"role": "review", "model": "model-b"}}}
        candidate = {"author_id": "a", "snapshot": {"digest": "commit"}}
        report = {"artifact_digest": "commit", "reviewer_id": "r", "independent": True, "verdict": "pass", "rubric": [{"id": key, "status": "pass", "evidence": ["Inspected fixture"]} for key in ("correctness", "architecture", "test_quality")], "findings": []}
        with self.assertRaisesRegex(loop.LoopError, "not demonstrated"):
            loop.validate_review(report, run, candidate)
        run["workers"]["a"]["model"] = "model-b"
        with self.assertRaisesRegex(loop.LoopError, "not demonstrated"):
            loop.validate_review(report, run, candidate)
        run["workers"]["a"]["model"] = "model-a"
        self.assertEqual(loop.validate_review(report, run, candidate)["verdict"], "pass")
