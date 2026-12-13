from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/loop-orchestrator/scripts/loopctl.py"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


loop = module("loopctl", CLI)
installer = module("installer", ROOT / "scripts/install.py")

sys_path = str(ROOT / "skills/loop-orchestrator/scripts")
import sys  # noqa: E402
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)
import json  # noqa: E402
from loop_config import load_profile, save_profile  # noqa: E402


class ProfilePath:
    """Lets tests edit the project config as JSON text; it is stored as TOML."""

    def __init__(self, root):
        self.state = Path(root) / ".loop"
        self.path = self.state / "config.toml"

    def read_text(self, *args, **kwargs):
        return json.dumps(load_profile(self.state))

    def write_text(self, text, *args, **kwargs):
        save_profile(self.state, json.loads(text))

    def read_bytes(self):
        return self.path.read_bytes()

    def exists(self):
        return self.path.exists()

    def unlink(self):
        self.path.unlink()


def profile_path(root):
    return ProfilePath(root)
