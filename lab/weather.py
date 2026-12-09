import math
from datetime import date

FIELDS = [
    "temp_mean",
    "temp_max",
    "temp_min",
    "feels_like",
    "precip_mm",
    "precip_hours",
    "snowfall",
    "wind_max",
    "humidity_max",
    "weather_code",
]


def _row(date, **kw):
    r = {"date": date}
    for f in FIELDS:
        r[f] = kw.get(f)
    return r


def _om_rows(d):
    n = len(d.get("time", []))

    def g(k):
        return d.get(k, [None] * n)

    return [
        _row(
            d["time"][i],
            temp_mean=g("temperature_2m_mean")[i],
            temp_max=g("temperature_2m_max")[i],
            temp_min=g("temperature_2m_min")[i],
            feels_like=g("apparent_temperature_max")[i],
            precip_mm=g("precipitation_sum")[i],
            precip_hours=g("precipitation_hours")[i],
            snowfall=g("snowfall_sum")[i],
            wind_max=g("wind_speed_10m_max")[i],
            weather_code=g("weather_code")[i],
        )
        for i in range(n)
    ]


def normalize(payload):
    dates = payload["time"]
    if not isinstance(dates, list) or len(set(dates)) != len(dates):
        raise ValueError("Ожидаются уникальные даты")
    for day in dates:
        date.fromisoformat(day)
    for k, values in payload.items():
        if k == "time":
            continue
        if not isinstance(values, list) or len(values) != len(dates):
            raise ValueError("Разная длина рядов")
        if any(
            v is not None and (type(v) not in (int, float) or not math.isfinite(v))
            for v in values
        ):
            raise ValueError("Некорректное наблюдение")
    return _om_rows(payload)


def demo():
    rows = normalize(
        {
            "time": ["2024-01-01", "2024-01-02"],
            "temperature_2m_mean": [0, 3],
            "precipitation_sum": [0, None],
        }
    )
    return [{k: r[k] for k in ("date", "temp_mean", "precip_mm")} for r in rows]
