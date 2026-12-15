"""Статическая панель для трёх учебных рядов."""

import json
import shutil
from pathlib import Path

from lab.dashboard import ASSETS, legacy, report

dest = Path("_site")
dest.mkdir(exist_ok=True)
(dest / "review").mkdir(exist_ok=True)
for name in ASSETS:
    shutil.copyfile(Path("lab") / name, dest / name)
for key in "ABC":
    periods = report(key)
    for folder, data in [(dest, legacy(periods[0])), (dest / "review", periods)]:
        (folder / (key + ".json")).write_text(
            json.dumps(data, allow_nan=False), encoding="utf-8"
        )
