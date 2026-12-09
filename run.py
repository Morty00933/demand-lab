"""Запуск примеров из корня проекта."""

import argparse
import importlib
import json

NAMES = [
    "short_term",
    "annual",
    "dashboard",
    "promo",
    "factors",
    "accounts",
    "schedule",
    "inventory",
    "episodes",
    "weather",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "name", choices=[*NAMES, "all", "serve"], default="all", nargs="?"
    )
    name = parser.parse_args().name
    if name == "serve":
        from lab.dashboard import serve

        serve()
        return
    for module in NAMES if name == "all" else [name]:
        result = importlib.import_module("lab." + module).demo()
        print(module, json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
