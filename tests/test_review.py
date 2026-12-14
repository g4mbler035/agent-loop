import copy
import unittest
from support import loop


class ReviewContractTests(unittest.TestCase):
    def setUp(self):
        self.run = {"criteria": [{"id": "AC-1", "required": True}, {"id": "AC-2", "required": False}]}
        self.candidate = {"author_id": "author-1", "snapshot": {"digest": "abc"}}
        self.report = {"reviewer_id": "review-1", "independent": True, "artifact_digest": "abc", "verdict": "pass", "criteria": [{"id": "AC-1", "status": "pass", "evidence": ["source, page 3"]}, {"id": "AC-2", "status": "not_checked", "evidence": ["Optional extension unavailable"]}], "findings": []}

    def validate(self):
        return loop.validate_review(self.report, self.run, self.candidate)

    def test_optional_gap_does_not_block_required_success(self):
        self.assertEqual(self.validate()["verdict"], "pass")

    def test_self_review_rejected(self):
        self.report["reviewer_id"] = "author-1"
        with self.assertRaises(loop.LoopError):
            self.validate()

    def test_missing_or_duplicate_criteria_rejected(self):
        self.report["criteria"][1] = copy.deepcopy(self.report["criteria"][0])
        with self.assertRaises(loop.LoopError):
            self.validate()

    def test_pass_requires_evidence_and_all_required_criteria(self):
        for change in ({"status": "not_checked"}, {"status": "fail"}, {"evidence": []}):
            original = copy.deepcopy(self.report)
            self.report["criteria"][0].update(change)
            with self.assertRaises(loop.LoopError):
                self.validate()
            self.report = original

    def test_blocking_findings_cannot_be_approved(self):
        self.report["findings"] = [{"id": "R1", "severity": "blocking", "fails": "AC-1", "question": "What about the conflicting source?", "evidence": "Source B, p. 4", "requested_change": "Resolve or qualify", "resolution_condition": "Scope matches evidence"}]
        with self.assertRaises(loop.LoopError):
            self.validate()
        self.report["verdict"] = "revise"
        self.assertEqual(self.validate()["verdict"], "revise")

    def test_wrong_candidate_rejected(self):
        self.report["artifact_digest"] = "old"
        with self.assertRaises(loop.LoopError):
            self.validate()

    def test_claimed_independence_is_required(self):
        self.report["independent"] = False
        with self.assertRaises(loop.LoopError):
            self.validate()
