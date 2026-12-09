"""Статическая панель для трёх учебных рядов."""

import json
from pathlib import Path

from lab.dashboard import dataset

dest = Path("_site")
dest.mkdir(exist_ok=True)
html = Path("lab/index.html").read_text(encoding="utf-8")
(dest / "index.html").write_text(
    html.replace("<body>", '<body data-static="yes">'), encoding="utf-8"
)
for key in "ABC":
    (dest / (key + ".json")).write_text(
        json.dumps(dataset(key), allow_nan=False), encoding="utf-8"
    )
