#!/usr/bin/env python3
"""Check this package's skill frontmatter, invocation policy, and local references."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
PUBLIC = {"loop-setup", "loop-design", "loop-run", "loop-research", "loop-learn", "loop-orchestrator"}


def validate():
    errors = []
    directories = sorted(path for path in SKILLS.iterdir() if path.is_dir())
    for directory in directories:
        path = directory / "SKILL.md"
        text = path.read_text(encoding="utf-8")
        front = text.split("---", 2)
        if len(front) != 3 or not re.search(rf"^name: {re.escape(directory.name)}$", front[1], re.M) or not re.search(r"^description: .+", front[1], re.M):
            errors.append(f"{path}: invalid frontmatter")
        if directory.name in PUBLIC:
            policy = (directory / "agents/openai.yaml").read_text(encoding="utf-8")
            if "allow_implicit_invocation: false" not in policy or "disable-model-invocation: true" not in front[1]:
                errors.append(f"{path}: explicit invocation policy missing")
        body = front[2] if len(front) == 3 else ""
        if directory.name != "loop-orchestrator" and len(re.findall(r"^\d+\. \*\*", body, re.M)) < 3:
            errors.append(f"{path}: entry skills use numbered steps")
        if len(re.findall(r"^\d+\. \*\*", body, re.M)) > body.count("Done when:"):
            errors.append(f"{path}: every step needs a 'Done when:' line")
        for document in directory.rglob("*.md"):
            # Installed skills see only skills/: name package files by link, never by bare path.
            bare = re.findall(r"(?<![\[(/])`(?:templates|examples)/[^`]*`(?!\])", document.read_text(encoding="utf-8"))
            if bare:
                errors.append(f"{document}: bare package path {bare[0]}; use a relative link")
            for link in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
                if "://" not in link and not link.startswith("#"):
                    target = (document.parent / link.split("#")[0]).resolve()
                    if not target.is_relative_to(SKILLS) or not target.exists():
                        errors.append(f"{document}: broken or unpackaged reference {link}")
    if len(directories) != 6:
        errors.append("Expected six skill directories")
    return errors


if __name__ == "__main__":
    errors = validate()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print("Validated six skills, invocation policies, and packaged references.")
