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
