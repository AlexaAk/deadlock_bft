"""Check scaffold, not application. Python 3.9+."""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
errors = []
for name in ('AGENTS.md', 'START-HERE.md', 'docs/README.md', 'docs/PROJECT-CONTEXT.md', 'docs/DECISIONS.md', 'tasks/_task.template.md'):
    if not (root / name).is_file():
        errors.append('Missing ' + name)
for path in (root / '.agents/skills').glob('*/SKILL.md'):
    text = path.read_text(encoding='utf-8')
    if not text.startswith('---\n') or 'name: ' + path.parent.name + '\n' not in text or 'description: ' not in text:
        errors.append('Invalid skill header: ' + str(path))
for path in root.rglob('*.toml'):
    if any(line.strip() and not line.lstrip().startswith('#') for line in path.read_text(encoding='utf-8').splitlines()):
        errors.append('Configuration now has active values: add a TOML parser check')
for path in root.rglob('*.md'):
    for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
        if '://' not in target and not target.startswith('#') and not (path.parent / target.split('#')[0]).exists():
            errors.append('Broken link: ' + str(path) + ': ' + target)
if errors:
    raise SystemExit('\n'.join(errors))
print('OK: required files, skill headers, comment-only configuration and local Markdown links')
