"""Экспорт синтетической демобазы без аутентификационных секретов."""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import date, datetime, time
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--database", required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
source = Path(args.database).resolve()
if not source.is_file() or root / "local" not in source.parents:
    parser.error("Нужна существующая синтетическая база внутри local проекта.")
evidence = root / "local/context/portable-reviewed-demo"
evidence.mkdir(parents=True, exist_ok=True)
backup = evidence / ("snapshot-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".sqlite3")
with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as db, sqlite3.connect(backup) as copy:
    db.backup(copy)
sys.path.insert(0, str(root / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_SECRET_KEY", "local-export-only")
import django
from django.conf import settings
settings.DATABASES["default"]["NAME"] = backup
django.setup()
from django.apps import apps
from django.core import serializers
from django.core.serializers.json import DjangoJSONEncoder

class ExactEncoder(DjangoJSONEncoder):
    def default(self, value):
        if isinstance(value, (datetime, date, time)):
            return value.isoformat()
        return super().default(value)

rows = []
excluded = {"password", "last_login", "email", "is_staff", "groups", "user_permissions"}
for model in sorted(apps.get_app_config("core").get_models(), key=lambda m: m._meta.label_lower):
    objects = json.loads(serializers.serialize("json", model.objects.order_by("pk"), cls=ExactEncoder))
    for row in objects:
        if row["model"] == "core.appuser":
            for field in excluded:
                row["fields"].pop(field, None)
            if row["fields"].get("is_superuser") and row["fields"]["username"] != "workspace-demo-admin":
                raise RuntimeError("Неожиданный superuser в источнике; экспорт остановлен.")
        rows.append(row)
target = root / "backend/core/fixtures/reviewed_demo.json"
target.parent.mkdir(parents=True, exist_ok=True)
payload = (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
target.write_bytes(payload)
counts = {}
for row in rows:
    counts[row["model"]] = counts.get(row["model"], 0) + 1
manifest = {"sha256": hashlib.sha256(payload).hexdigest(), "counts": counts,
            "excluded_user_fields": sorted(excluded), "kind": "synthetic-reviewed-demo"}
target.with_name("reviewed_demo.manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(evidence / "export-result.json").write_text(json.dumps({**manifest, "backup": str(backup)}, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(manifest, ensure_ascii=True))
