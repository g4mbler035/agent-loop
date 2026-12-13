from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from support import installer


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.targets = [root / "codex", root / "claude"]

    def test_identical_install_preserves_unrelated_skills_and_updates(self):
        for target in self.targets:
            (target / "existing").mkdir(parents=True)
            (target / "existing/SKILL.md").write_text("existing user skill")
        result = installer.install(self.targets)
        self.assertEqual(result["skills"], 6)
        self.assertTrue(installer.install(self.targets, check=True)["verified"])
        installer.install(self.targets)
        for target in self.targets:
            self.assertEqual((target / "existing/SKILL.md").read_text(), "existing user skill")

    def test_unmanaged_collision_does_not_modify_either_destination(self):
        collision = self.targets[1] / "loop-research"
        collision.mkdir(parents=True)
        (collision / "SKILL.md").write_text("user-owned")
        with self.assertRaises(ValueError):
            installer.install(self.targets)
        self.assertFalse(self.targets[0].exists())
        self.assertEqual((collision / "SKILL.md").read_text(), "user-owned")

    def test_local_modifications_are_preserved(self):
        installer.install(self.targets)
        modified = self.targets[1] / "loop-research/SKILL.md"
        modified.write_text("local modification")
        before = installer.hashes(self.targets[0])
        with self.assertRaises(ValueError):
            installer.install(self.targets)
        self.assertEqual(installer.hashes(self.targets[0]), before)
        self.assertEqual(modified.read_text(), "local modification")

    def test_failure_during_second_destination_rolls_back(self):
        installer.install(self.targets)
        before = [installer.hashes(target) for target in self.targets]
        original = Path.rename

        def fail_one(path, target):
            if ".agent-loop-stage-" in str(path) and Path(target) == self.targets[1] / "loop-research":
                raise OSError("Simulated install failure")
            return original(path, target)

        with patch.object(Path, "rename", fail_one):
            with self.assertRaises(OSError):
                installer.install(self.targets)
        self.assertEqual([installer.hashes(target) for target in self.targets], before)
        self.assertTrue(installer.install(self.targets, check=True)["verified"])

    def test_repair_archives_edits_and_restores_missing_skill(self):
        import shutil
        installer.install(self.targets)
        edited = self.targets[0] / "loop-run/SKILL.md"
        edited.write_text("my customization")
        shutil.rmtree(self.targets[1] / "loop-run")
        self.assertEqual(len(installer.install(self.targets, plan=True)["conflicts"]), 2)
        result = installer.install(self.targets, repair=True)
        self.assertEqual((Path(result["backups"][0]) / "loop-run/SKILL.md").read_text(), "my customization")
        self.assertTrue(installer.install(self.targets, check=True)["verified"])

    def test_uninstall_preserves_unrelated_and_archives_package(self):
        installer.install(self.targets)
        for target in self.targets:
            (target / "unrelated").mkdir()
        result = installer.install(self.targets, uninstall=True)
        self.assertEqual(result["skills"], 0)
        for target in self.targets:
            self.assertFalse((target / "loop-run").exists())
            self.assertTrue((target / "unrelated").exists())
            self.assertFalse((target / installer.MANIFEST).exists())

    def test_v01_reviewer_skills_migrate_to_backed_up_role_references(self):
        import json
        installer.install(self.targets)
        retired = ["loop-review-" + name for name in ("design", "implementation", "research", "learning")]
        for target in self.targets:
            manifest = target / installer.MANIFEST
            value = json.loads(manifest.read_text())
            value["version"] = "0.1.0"
            for name in retired:
                old = target / name
                old.mkdir()
                (old / "SKILL.md").write_text("Old managed reviewer instructions")
                value["skills"][name] = installer.hashes(old)
            manifest.write_text(json.dumps(value))
        result = installer.install(self.targets)
        self.assertTrue(installer.install(self.targets, check=True)["verified"])
        for target, backup in zip(self.targets, result["backups"]):
            for name in retired:
                self.assertFalse((target / name).exists())
                self.assertEqual((Path(backup) / name / "SKILL.md").read_text(), "Old managed reviewer instructions")
            self.assertTrue((target / "loop-orchestrator/references/roles/review-implementation.md").is_file())
