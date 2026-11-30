"""Check scaffold, not application. Python 3.11+."""

import re
import tomllib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
errors = []
for name in (
    "AGENTS.md",
    "START-HERE.md",
    "docs/README.md",
    "docs/PROJECT-CONTEXT.md",
    "docs/DECISIONS.md",
    "tasks/_task.template.md",
):
    if not (root / name).is_file():
        errors.append("Missing " + name)
for path in (root / ".agents/skills").glob("*/SKILL.md"):
    text = path.read_text(encoding="utf-8")
    if (
        not text.startswith("---\n")
        or "name: " + path.parent.name + "\n" not in text
        or "description: " not in text
    ):
        errors.append("Invalid skill header: " + str(path))
for path in root.rglob("*.toml"):
    if ".venv" in path.relative_to(root).parts:
        continue
    try:
        with path.open("rb") as config:
            tomllib.load(config)
    except tomllib.TOMLDecodeError as error:
        errors.append(f"Invalid TOML: {path}: {error}")
for path in root.rglob("*.md"):
    if ".venv" in path.relative_to(root).parts:
        continue
    for target in re.findall(
        r"\[[^\]]*\]\(([^)]+)\)", path.read_text(encoding="utf-8")
    ):
        if (
            "://" not in target
            and not target.startswith("#")
            and not (path.parent / target.split("#")[0]).exists()
        ):
            errors.append("Broken link: " + str(path) + ": " + target)
if errors:
    raise SystemExit("\n".join(errors))
print("OK: required files, skill headers, TOML and local Markdown links")
