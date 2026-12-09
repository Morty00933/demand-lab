import json
import os
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pandas as pd

from .short_term import predict


def dataset(key):
    if key not in ("A", "B", "C"):
        raise ValueError("Неизвестный ряд")
    seed = ord(key)
    start = date(2024, 1, 1)
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=210)
    campaign = ((np.arange(210) + seed) % 17 < 3).astype(int)
    actual = np.array(
        16
        + (seed - 65) * 12
        + campaign * (seed - 60) * 2
        + 6 * (dates.weekday >= 5)
        + rng.normal(0, 2, 210)
    ).round()
    forecasts = predict(actual[:-14], dates, campaign)
    return [
        {
            "day": (start + timedelta(days=i + 196)).isoformat(),
            "actual": int(actual[i + 196]),
            "forecast": round(float(v), 1),
            "promo": bool(campaign[i + 196]),
        }
        for i, v in enumerate(forecasts)
    ]


def demo():
    rows = dataset("A")
    return {"days": len(rows), "first": rows[0]}


def serve():
    cache = {"/api/" + k: json.dumps(dataset(k)).encode() for k in "ABC"}
    cache["/"] = Path(__file__).with_name("index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in cache:
                self.send_error(404)
                return
            body = cache[self.path]
            self.send_response(200)
            self.send_header(
                "Content-Type",
                ("text/html" if self.path == "/" else "application/json")
                + "; charset=utf-8",
            )
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(
        (os.getenv("DEMO_BIND", "127.0.0.1"), 8765), Handler
    ) as server:
        print("http://127.0.0.1:8765", flush=True)
        server.serve_forever()
