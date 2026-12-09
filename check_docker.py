"""Проверка готового образа в отдельных одноразовых контейнерах."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from run import NAMES

ROOT = Path(__file__).resolve().parent


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], cwd=ROOT, text=True, encoding="utf-8"
    ).strip()


def main():
    for name in NAMES:
        if shutil.disk_usage(ROOT).free < 2 * 1024**3:
            raise SystemExit("Менее 2 ГиБ свободного места. Проверка остановлена.")
        container = f"lab-check-{os.getpid()}-{name.replace('_', '-')}"
        output = docker(
            "compose",
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--name",
            container,
            "demo",
            name,
        )
        if docker("ps", "-aq", "--filter", f"name=^/{container}$"):
            raise RuntimeError(f"Контейнер остался после проверки {name}")
        label, payload = output.split(" ", 1)
        if label != name or not json.loads(payload):
            raise RuntimeError(f"Некорректный результат {name}")
        print(output, flush=True)
    print(
        docker(
            "compose",
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--entrypoint",
            "python",
            "demo",
            "-m",
            "unittest",
            "discover",
            "-s",
            "tests",
            "-v",
        )
    )


if __name__ == "__main__":
    main()
