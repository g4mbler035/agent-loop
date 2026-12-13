"""TOML configuration: the global and project config files, feature folders,
and conversion from the 0.3 layout (profile.json, profile.md, test-recipe.md,
brief.md, criteria.json). Reading uses the standard library's tomllib."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import tomllib

from loop_core import LoopError, read_json

BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


# ----------------------------------------------------------------- writing ---

def _key(name):
    return name if BARE_KEY.fullmatch(name) else json.dumps(name)


def _string(text):
    if "\n" in text and "'''" not in text and not re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text):
        return "'''\n" + text + "'''"
    return json.dumps(text, ensure_ascii=False)


def _inline(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        return "[" + ", ".join(_inline(v) for v in value if v is not None) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_key(k)} = {_inline(v)}" for k, v in value.items() if v is not None) + "}"
    raise LoopError(f"Cannot write {type(value).__name__} to TOML")


def _table_list(value):
    return isinstance(value, list) and value and all(isinstance(v, dict) for v in value)


def _table(lines, path, table):
    scalars = {k: v for k, v in table.items() if v is not None and not isinstance(v, dict) and not _table_list(v)}
    if path and (scalars or not table):
        lines += ["", "[" + ".".join(_key(p) for p in path) + "]"]
    lines += [f"{_key(k)} = {_inline(v)}" for k, v in scalars.items()]
    for name, value in table.items():
        if isinstance(value, dict):
            _table(lines, path + [name], value)
    for name, value in table.items():
        if _table_list(value):
            for item in value:
                lines += ["", "[[" + ".".join(_key(p) for p in path + [name]) + "]]"]
                lines += [f"{_key(k)} = {_inline(v)}" for k, v in item.items() if v is not None]


def toml_dumps(value, header=""):
    lines = [header.rstrip("\n")] if header else []
    _table(lines, [], value)
    return "\n".join(lines).lstrip("\n") + "\n"


# ----------------------------------------------------------------- reading ---

def read_toml(path):
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise LoopError(f"Cannot read TOML at {path}: {exc}") from exc


def project_config(state):
    return state / "config.toml"


def legacy_layout(state):
    return (state / "profile.json").exists() and not project_config(state).exists()


def load_profile(state):
    """The project config as the internal profile dict."""
    path = project_config(state)
    if not path.exists():
        if legacy_layout(state):
            raise LoopError("This project uses the 0.3 layout (profile.json). Run `convert` to move it to .loop/config.toml", reason="legacy_layout")
        raise LoopError(f"No project config at {path}; run loop-setup (`init`)")
    profile = read_toml(path)
    profile.setdefault("version", 1)
    return profile


def save_profile(state, profile, header=""):
    project_config(state).write_text(toml_dumps(profile, header), encoding="utf-8")


def load_feature(folder):
    """spec.md, the criteria, and feature-level settings from a feature folder."""
    spec, config = folder / "spec.md", folder / "feature.toml"
    if not spec.is_file() or not config.is_file():
        if (folder / "brief.md").exists() or (folder / "criteria.json").exists():
            raise LoopError(f"{folder} uses the 0.3 names (brief.md, criteria.json). Run `convert`", reason="legacy_layout")
        raise LoopError(f"{folder} needs spec.md and feature.toml (loop-design writes both)")
    feature = read_toml(config)
    criteria = feature.pop("criteria", None)
    return spec.read_bytes(), criteria, feature


# -------------------------------------------------------------- conversion ---

def convert(state, user_home):
    """Move a 0.3 project to the TOML layout; old files go to .loop/backup-0.3/."""
    backup = state / "backup-0.3"
    done = []
    conflicts = []
    features = [f for f in (sorted((state / "features").glob("*/")) if (state / "features").is_dir() else [])
                if (f / "brief.md").exists() or (f / "criteria.json").exists()]
    if legacy_layout(state) and project_config(state).exists():
        conflicts.append(".loop/config.toml already exists")
    for name in ("profile.json", "profile.md", "test-recipe.md"):
        if legacy_layout(state) and (backup / name).exists():
            conflicts.append(f"backup-0.3/{name} already exists")
    for folder in features:
        for old, new in (("brief.md", "spec.md"), ("criteria.json", "feature.toml")):
            if (folder / old).exists() and (folder / new).exists():
                conflicts.append(f"features/{folder.name}: both {old} and {new}")
            if (folder / old).exists() and (backup / "features" / folder.name / old).exists():
                conflicts.append(f"backup-0.3/features/{folder.name}/{old} already exists")
    defaults = user_home / "defaults.json"
    if defaults.exists() and not (user_home / "config.toml").exists() and (user_home / "defaults.json.bak").exists():
        conflicts.append(f"{user_home / 'defaults.json.bak'} already exists")
    if conflicts:
        raise LoopError("convert changed nothing; resolve these first (keep the newer file, move the other away): " + "; ".join(conflicts), reason="convert_conflict")
    if legacy_layout(state):
        profile = read_json(state / "profile.json")
        for name, field in (("profile.md", ("context", "notes")), ("test-recipe.md", ("recipe", "notes"))):
            if (state / name).exists():
                profile.setdefault(field[0], {})[field[1]] = (state / name).read_text(encoding="utf-8")
        save_profile(state, profile, "# agent-loop project config (converted from 0.3)")
        for name in ("profile.json", "profile.md", "test-recipe.md"):
            if (state / name).exists():
                backup.mkdir(exist_ok=True)
                shutil.move(str(state / name), backup / name)
        done.append("config.toml")
    for folder in features:
        brief, criteria = folder / "brief.md", folder / "criteria.json"
        target = backup / "features" / folder.name
        target.mkdir(parents=True, exist_ok=True)
        if criteria.exists():
            (folder / "feature.toml").write_text(toml_dumps({"criteria": read_json(criteria)}, "# Feature settings: max_rounds, overrides, criteria"), encoding="utf-8")
            shutil.move(str(criteria), target / "criteria.json")
        if brief.exists():
            shutil.copy2(brief, target / "brief.md")
            brief.rename(folder / "spec.md")
        done.append(f"features/{folder.name}")
    if defaults.exists() and not (user_home / "config.toml").exists():
        (user_home / "config.toml").write_text(toml_dumps(read_json(defaults), "# agent-loop global config (converted from defaults.json)"), encoding="utf-8")
        defaults.rename(user_home / "defaults.json.bak")
        done.append(str(user_home / "config.toml"))
    elif defaults.exists():
        done.append(f"skipped {defaults}: {user_home / 'config.toml'} already exists; merge it by hand, then remove defaults.json")
    return done
