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
