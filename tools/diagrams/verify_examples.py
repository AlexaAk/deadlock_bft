"""Generate examples with timeouts and validate SVG structure and expected labels."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(__file__).resolve().parent
out = root / "generated"
out.mkdir(exist_ok=True)
cases = [
    (
        "gen_er.py",
        ["examples/chen.json", "generated/chen.svg"],
        "chen.svg",
        ["Team", "Ticket"],
    ),
    (
        "gen_crowsfoot.py",
        ["generated/crowsfoot.svg", "examples/crowsfoot.json"],
        "crowsfoot.svg",
        ["TEAM", "TICKET"],
    ),
    (
        "gen_class.py",
        ["generated/classes.svg", "examples/classes.mmd"],
        "classes.svg",
        ["Form", "Service", "Ticket"],
    ),
    (
        "gen_class_canvas.py",
        ["generated/canvas.svg", "examples/classes.mmd"],
        "canvas.svg",
        ["Form", "Service", "Ticket"],
    ),
    (
        "gen_seq.py",
        ["examples/sequence.mmd", "generated/sequence.svg"],
        "sequence.svg",
        ["User", "Validate", "Result"],
    ),
]
report = []
for script, args, filename, labels in cases:
    result = subprocess.run(
        [sys.executable, script, *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(f"{script}: {result.stderr}")
    tree = ET.parse(out / filename)
    svg = tree.getroot()
    assert svg.tag == "{http://www.w3.org/2000/svg}svg"
    dimensions = svg.attrib.get("viewBox", "").split()
    width = svg.attrib.get("width", dimensions[2] if dimensions else "")
    height = svg.attrib.get("height", dimensions[3] if dimensions else "")
    assert float(width) > 0 and float(height) > 0
    text = " ".join(svg.itertext())
    assert all(label in text for label in labels), (script, text)
    report.append(
        {
            "script": script,
            "returncode": result.returncode,
            "svg": filename,
            "width": width,
            "height": height,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    )
    print(script, "OK", width, height)
# Missing model must fail without silently reading a personal vault.
for script in (
    "gen_er.py",
    "gen_crowsfoot.py",
    "gen_class.py",
    "gen_class_canvas.py",
    "gen_seq.py",
):
    result = subprocess.run(
        [sys.executable, script], cwd=root, capture_output=True, timeout=10
    )
    assert result.returncode != 0, script
(out / "verification.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
)
print("5 SVG examples and 5 missing-input failures verified")
