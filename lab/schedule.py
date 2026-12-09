import json
import math
from datetime import date, timedelta
from decimal import Decimal

VERSION = "weekday-demo"


def target_key(target):
    """Other — тип единицы, без фиктивного ERP-клиента или товара."""
    if target.get("kind") == "other_total" and set(target) == {"kind"}:
        return "other_total"
    if (
        target.get("kind") == "other_product"
        and set(target) == {"kind", "product_id"}
        and isinstance(target.get("product_id"), str)
        and target["product_id"]
    ):
        return "other_product:" + json.dumps(
            [target["product_id"]], ensure_ascii=False, separators=(",", ":")
        )
    if (
        target.get("kind") == "client_product"
        and set(target) == {"kind", "client_id", "product_id"}
        and all(
            isinstance(target.get(k), str) and target[k]
            for k in ("client_id", "product_id")
        )
    ):
        return "client_product:" + json.dumps(
            [target["client_id"], target["product_id"]],
            ensure_ascii=False,
            separators=(",", ":"),
        )
    raise ValueError("Некорректная типизированная единица прогноза.")


def _daily_series(values, days, observed, introduced=None):
    return [
        None
        if introduced and day < introduced
        else values[day]
        if day in values
        else Decimal(0)
        if day in observed
        else None
        for day in days
    ]


def _known_history(values, observed, first_physical, introduced=None):
    if first_physical is None:
        return 0
    floor = max(first_physical, introduced) if introduced else first_physical
    available = {
        day for day, value in values.items() if day >= floor and value is not None
    }
    available.update(
        day
        for day in observed
        if day >= floor and values.get(day, Decimal(0)) is not None
    )
    return len(available)


def _coverage(series, days, first_physical, cutoff):
    known = [value for value in series if value is not None]
    return {
        "known_days": len(known),
        "unknown_days": len(series) - len(known),
        "positive_days": sum(value > 0 for value in known),
        "negative_days": sum(value < 0 for value in known),
        "history_start": days[0].isoformat(),
        "history_end": cutoff.isoformat(),
        "first_observed": first_physical.isoformat() if first_physical else None,
        "history_span_days": (cutoff - first_physical).days + 1
        if first_physical
        else 0,
    }


def _resolve_schedule(target, schedules):
    keys = [target_key(target)]
    if target["kind"] == "client_product":
        keys.append("client:" + target["client_id"])
    elif target["kind"] == "other_product":
        keys.append("other_total")
    keys.append("default")
    for key in keys:
        if key in schedules:
            return dict(schedules[key]), key
    return {"mode": "auto", "weekdays": []}, "auto"


def _fit(
    target,
    values,
    days,
    observed,
    first_physical,
    policy,
    *,
    empty=False,
    introduced=None,
    member_clients=0,
    member_products=0,
    cold_start_members=0,
):
    series = _daily_series(values, days, observed, introduced)
    coverage = _coverage(series, days, first_physical, days[-1])
    # Возвратный net-день сохраняется в факте; не считается нулевым спросом модели.
    usable = [None if value is not None and value < 0 else value for value in series]
    usable_days = sum(value is not None for value in usable)
    coverage["model_known_days"] = usable_days
    coverage["history_known_days"] = _known_history(
        values, observed, first_physical, introduced
    )
    coverage["introduced_date"] = introduced.isoformat() if introduced else None
    coverage["members_without_physical_history"] = cold_start_members
    coverage["new_member_increment_not_individually_estimated"] = cold_start_members > 0
    status = "ok"
    if not first_physical:
        status = "cold_start_no_physical_history"
    elif coverage["history_span_days"] < policy["min_history_days"]:
        status = "cold_start_short_history"
    elif coverage["history_known_days"] < policy["min_history_days"]:
        status = "insufficient_known_history_span"
    elif usable_days < min(policy["window_days"], policy["min_history_days"]):
        status = "insufficient_known_history"
    totals, counts = [Decimal(0)] * 7, [0] * 7
    for day, value in zip(days, usable):
        if value is not None:
            totals[day.weekday()] += value
            counts[day.weekday()] += 1
    coverage["weekday_known_days"] = counts
    if status == "ok" and not all(counts):
        status = "missing_weekday_exposure"
    means = [
        float(total / count) if count else None for total, count in zip(totals, counts)
    ]
    mass = math.fsum(means) if status == "ok" else None
    schedule, schedule_source = _resolve_schedule(target, policy["schedules"])
    model_available = status == "ok"
    weights = [0.0] * 7
    if empty:
        status, mass, model_available = "empty_other", 0.0, True
        schedule = {"mode": "auto", "weekdays": []}
        schedule_source = "structurally_empty_other"
    elif schedule["mode"] == "closed":
        status = (
            "calendar_closed" if model_available else "calendar_closed_base_unknown"
        )
    elif schedule["mode"] == "manual":
        allowed = schedule["weekdays"]
        if model_available:
            denominator = math.fsum(means[j] for j in allowed)
            if denominator > 0:
                weights = [
                    means[j] / denominator if j in allowed else 0.0 for j in range(7)
                ]
            else:
                weights = [
                    1.0 / len(allowed) if j in allowed else 0.0 for j in range(7)
                ]
                schedule_source += ":uniform_no_historical_support"
    elif model_available:
        schedule["weekdays"] = [j for j, value in enumerate(means) if value > 0]
        weights = [value / mass for value in means] if mass else [0.0] * 7
        schedule_source = "auto_observed_positive_weekdays"
    else:
        schedule["weekdays"] = None
        schedule_source = "auto_unavailable_incomplete_history"
    return {
        "target_key": target_key(target),
        "target": dict(target),
        "method": VERSION,
        "status": status,
        "forecast_available": model_available or schedule["mode"] == "closed",
        "model_available": model_available,
        "weekly_mass_kg": mass,
        "weekday_means_kg": means,
        "weekday_weights": weights,
        "schedule": {**schedule, "source": schedule_source},
        "coverage": coverage,
        "member_clients_count": member_clients,
        "member_products_count": member_products,
    }


def demo():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(28)]
    history = {d: Decimal(d.weekday() + 1) for d in days}
    policy = {
        "min_history_days": 14,
        "window_days": 28,
        "schedules": {"default": {"mode": "manual", "weekdays": [1, 3]}},
    }
    result = _fit(
        {"kind": "other_product", "product_id": "A"},
        history,
        days,
        set(days),
        days[0],
        policy,
    )
    return {
        "weekly": result["weekly_mass_kg"],
        "days": [
            round(w * result["weekly_mass_kg"], 2) for w in result["weekday_weights"]
        ],
    }
