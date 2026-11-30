"""One-time import adapter. Usage: python import_from_vkr.py SOURCE_TOOLS_DIR."""

import ast
import hashlib
import json
import sys
from pathlib import Path

dest = Path(__file__).resolve().parent
source = Path(sys.argv[1])
manifest = []
for name in (
    "gen_er.py",
    "gen_crowsfoot.py",
    "gen_class.py",
    "gen_class_canvas.py",
    "gen_seq.py",
):
    raw = (source / name).read_bytes()
    text = raw.decode("utf-8-sig")
    if name == "gen_er.py":
        text = text[: text.index("# ==================== СПЕЦИФИКАЦИИ МОДУЛЕЙ")]
        text = (
            "\n".join(
                line for line in text.splitlines() if not line.startswith("OUT =")
            )
            + "\n"
        )
        text = text.replace(
            "W = (maxx - minx) + 2 * PAD",
            "W = max(520, (maxx - minx) + 2 * PAD)  # room for legend",
        )
        text += """
if __name__ == "__main__":
    import json, sys
    from pathlib import Path
    if len(sys.argv) != 3:
        raise SystemExit("Usage: gen_er.py MODEL.json OUTPUT.svg")
    model = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    if not model.get("ents"):
        raise SystemExit("Model must contain nonempty ents")
    Path(sys.argv[2]).write_text(gen(model), encoding="utf-8")
"""
    elif name == "gen_crowsfoot.py":
        start = text.index("ENT = {")
        end = text.index("CH = ", start)
        text = text[:start] + "ENT = {}\nRELS = []\n" + text[end:]
        text = text.replace('TITLE = "Ядро"', 'TITLE = "ER diagram"')
        text = text[: text.index('if __name__ == "__main__":')]
        text = text.replace(" · линии не накладываются", "")
        text += """
if __name__ == "__main__":
    import json
    from pathlib import Path
    if len(sys.argv) != 3:
        raise SystemExit("Usage: gen_crowsfoot.py OUTPUT.svg MODEL.json")
    model = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig"))
    ENT, RELS, TITLE = model["ENT"], model["RELS"], model.get("TITLE", "ER diagram")
    if not ENT:
        raise SystemExit("Model must contain nonempty ENT")
    SIZE = {n: table_size(n, c) for n, c in ENT.items()}
    Path(sys.argv[1]).write_text(gen(), encoding="utf-8")
"""
    elif name.startswith("gen_class"):
        text = (
            "\n".join(
                "    default_src = None"
                if line.strip().startswith("default_src = ")
                else line
                for line in text.splitlines()
            )
            + "\n"
        )
        # Require an explicit source, never fall back to a personal vault.
        text = text.replace(
            "    classes, order, edges = parse(read_source(src_path))",
            '    if src_path is None:\n        raise SystemExit("Provide SOURCE.mmd or --src=SOURCE.md")\n    classes, order, edges = parse(read_source(src_path))',
        )
    elif name == "gen_seq.py":
        text = text.replace("topy + HEAD_H - 1, FS_NAME", "topy + HEAD_H + 16, FS_NAME")
    # Remove source project-specific introductory prose; retain algorithm comments.
    tree = ast.parse(text)
    if (
        tree.body
        and isinstance(tree.body[0], ast.Expr)
        and isinstance(tree.body[0].value, ast.Constant)
    ):
        lines = text.splitlines(keepends=True)
        node = tree.body[0]
        text = (
            "".join(lines[: node.lineno - 1])
            + '"""Adapted diagram generator. See README.md and PROVENANCE.json."""\n'
            + "".join(lines[node.end_lineno :])
        )
    ast.parse(text)
    (dest / name).write_text(text, encoding="utf-8")
    manifest.append(
        {
            "file": name,
            "source": "VKR/tools/" + name,
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "adapted_sha256": hashlib.sha256(text.encode()).hexdigest(),
        }
    )
(dest / "PROVENANCE.json").write_text(
    json.dumps(
        {
            "imported": "2026-11-30",
            "origin": "User-owned VKR project, imported by explicit request; no external license added",
            "files": manifest,
        },
        ensure_ascii=False,
        indent=2,
    ),
    encoding="utf-8",
)
