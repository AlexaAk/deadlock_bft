"""Запуск локального демо БФТ на новой синтетической SQLite."""

import argparse
import os
import sys
from getpass import getpass
from pathlib import Path
from tempfile import mkdtemp

import django
from django.conf import settings
from django.core.management import call_command
from django.core.management.utils import get_random_secret_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    password = os.environ.get("BFT_DEMO_PASSWORD") or getpass("Пароль для демо: ")
    if not password.strip():
        parser.error("Пароль для демо не должен быть пустым.")

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    os.environ["DJANGO_SECRET_KEY"] = get_random_secret_key()
    os.environ["DJANGO_DEBUG"] = "1"  # runserver обслуживает статику демо.
    directory = Path(mkdtemp(prefix="bft-demo-", dir=root / "local"))
    settings.DATABASES["default"]["NAME"] = directory / "demo.sqlite3"
    django.setup()

    call_command("migrate", verbosity=0)
    previous_password = os.environ.get("BFT_DEMO_PASSWORD")
    os.environ["BFT_DEMO_PASSWORD"] = password
    try:
        call_command("load_reviewed_demo")
    finally:
        if previous_password is None:
            os.environ.pop("BFT_DEMO_PASSWORD", None)
        else:
            os.environ["BFT_DEMO_PASSWORD"] = previous_password

    address = f"127.0.0.1:{args.port}"
    print(f"База: {directory / 'demo.sqlite3'}", flush=True)
    print(f"Вход: http://{address}/workspace/login/", flush=True)
    call_command("runserver", address, use_reloader=False)


if __name__ == "__main__":
    main()
