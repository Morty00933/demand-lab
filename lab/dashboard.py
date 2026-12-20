import json
import os
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pandas as pd

from .short_term import forecast_ewma_same_dow, predict

HORIZON = 14
ASSETS = {
    "index.html": "text/html",
    "dashboard.css": "text/css",
    "dashboard.js": "text/javascript",
    "orders.js": "text/javascript",
    "orders.xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def series(key):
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
    return dates, actual, campaign


def window(dates, actual, campaign, stop):
    """Факт с даты отсечения доступен только при сборке проверочных строк."""
    end = stop + HORIZON
    history = actual[:stop]
    calendar = campaign[:end]
    future = dates[stop:end]
    if stop < 56 or len(future) != HORIZON or len(actual) < end or len(calendar) != end:
        raise ValueError("Неполное окно проверки")
    if not dates[:end].equals(pd.date_range(dates[0], periods=end)):
        raise ValueError("Нужен непрерывный дневной календарь")
    if not np.isin(calendar, [0, 1]).all():
        raise ValueError("Неизвестный признак акции")
    fact = actual[stop:end]
    if (
        not np.isfinite(actual[:end]).all()
        or (actual[:end] < 0).any()
        or (actual[:end] % 1 != 0).any()
    ):
        raise ValueError("Нужны целые неотрицательные заказы")
    tree = predict(history, dates[:end], calendar, HORIZON)
    without = calendar.copy()
    without[stop:] = 0
    regular = predict(history, dates[:end], without, HORIZON)
    delayed = without.copy()
    delayed[stop + 1 :] = calendar[stop:-1]
    shifted = predict(history, dates[:end], delayed, HORIZON)
    smooth = forecast_ewma_same_dow(
        pd.DataFrame({"date": dates[:stop], "orders": history}), HORIZON, future
    )
    # Обе будущие недели используют только известную на дату среза историю.
    last = np.tile(history[-7:], 2)
    average = np.tile(history[-28:].reshape(4, 7).mean(axis=0), 2)
    profile = []
    for day in range(7):
        sample = history[(dates[:stop].weekday == day) & (calendar[:stop] == 0)]
        profile.append(
            {
                "count": len(sample),
                "mean": round(float(sample.mean()), 4) if sample.size else None,
            }
        )
    rows = []
    for i, dt in enumerate(future):
        values = (tree[i], smooth[i], last[i], average[i], regular[i], shifted[i])
        if not np.isfinite(values).all() or min(values) < 0:
            raise ValueError("Некорректный результат прогноза")
        rows.append(
            {
                "day": dt.date().isoformat(),
                "actual": int(fact[i]),
                "promo": bool(calendar[stop + i]),
                **dict(
                    zip(
                        ("forecast", "ewma", "last", "average", "without", "shifted"),
                        (round(float(x), 1) for x in values),
                        strict=True,
                    )
                ),
            }
        )
    return {
        "cutoff": dates[stop - 1].date().isoformat(),
        "history": stop,
        "profile": profile,
        "rows": rows,
    }


def report(key):
    dates, actual, campaign = series(key)
    return [
        window(dates, actual, campaign, len(dates) - n * HORIZON) for n in range(1, 5)
    ]


def dataset(key):
    """Исходный контракт /api/A и консольного примера."""
    dates, actual, campaign = series(key)
    return legacy(window(dates, actual, campaign, len(dates) - HORIZON))


def legacy(result):
    return [
        {k: row[k] for k in ("day", "actual", "forecast", "promo")}
        for row in result["rows"]
    ]


def demo():
    rows = dataset("A")
    return {"days": len(rows), "first": rows[0]}


def serve():
    cache = {}
    for name, mime in ASSETS.items():
        path = "/" if name == "index.html" else "/" + name
        cache[path] = (mime, Path(__file__).with_name(name).read_bytes())
    for key in "ABC":
        periods = report(key)
        for path, data in [
            ("/api/" + key, legacy(periods[0])),
            ("/review/" + key + ".json", periods),
        ]:
            cache[path] = (
                "application/json",
                json.dumps(data, allow_nan=False).encode(),
            )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in cache:
                self.send_error(404)
                return
            mime, body = cache[self.path]
            self.send_response(200)
            self.send_header(
                "Content-Type",
                mime if self.path.endswith(".xlsx") else mime + "; charset=utf-8",
            )
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(
        (os.getenv("DEMO_BIND", "127.0.0.1"), int(os.getenv("DEMO_PORT", "8765"))), Handler
    ) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
