import lightgbm as lgb
import numpy as np
import pandas as pd


def forecast_croston_sba(
    history: np.ndarray,
    horizon: int,
    alpha: float = 0.1,
    use_sba: bool = True,
) -> np.ndarray:
    h = np.asarray(history, dtype=float)
    if h.size == 0 or horizon <= 0:
        return np.zeros(max(horizon, 0), dtype=float)

    nonzero_idx = np.flatnonzero(h > 0)
    if nonzero_idx.size == 0:
        return np.zeros(horizon, dtype=float)

    Z = h[nonzero_idx]
    P = np.diff(np.concatenate([[-1], nonzero_idx])).astype(float)

    z_hat = Z[0]
    p_hat = P[0]
    for z, p in zip(Z[1:], P[1:]):
        z_hat = alpha * z + (1.0 - alpha) * z_hat
        p_hat = alpha * p + (1.0 - alpha) * p_hat

    rate = 0.0 if p_hat <= 0 else z_hat / p_hat
    if use_sba:
        rate *= 1.0 - alpha / 2.0

    return np.full(horizon, max(rate, 0.0), dtype=float)


def forecast_ewma_same_dow(
    df: pd.DataFrame,
    horizon: int,
    future_dates: pd.DatetimeIndex,
    alpha: float = 0.3,
) -> np.ndarray:
    """EWMA по day-of-week: 7 независимых α-уровней.

    df: columns [date, orders] — история одного SKU.
    future_dates: даты прогноза (используем .dayofweek для маппинга).

    Это «middle ground» между flat-EWMA и seasonal_naive: учит недельную
    сезонность, но не дублирует выброс прошлой недели.
    """
    if df.empty or horizon <= 0:
        return np.zeros(max(horizon, 0), dtype=float)
    work = df[["date", "orders"]].copy()
    work["date"] = pd.to_datetime(work["date"])
    work = work.sort_values("date").reset_index(drop=True)
    work["dow"] = work["date"].dt.dayofweek

    levels_by_dow: dict[int, float] = {}
    for dow, grp in work.groupby("dow"):
        ys = grp["orders"].astype(float).to_numpy()
        if ys.size == 0:
            continue
        level = float(ys[0])
        for y in ys[1:]:
            level = alpha * float(y) + (1.0 - alpha) * level
        levels_by_dow[int(dow)] = max(level, 0.0)

    fallback = float(np.mean(list(levels_by_dow.values()))) if levels_by_dow else 0.0
    out = np.array(
        [levels_by_dow.get(int(d.dayofweek), fallback) for d in future_dates],
        dtype=float,
    )
    return (
        out[:horizon]
        if out.size >= horizon
        else np.concatenate([out, np.full(horizon - out.size, fallback)])
    )


def predict(y, dates, scheduled, horizon=14):
    y = np.asarray(y, dtype=float)
    if (
        len(y) < 56
        or not np.isfinite(y).all()
        or min(y) < 0
        or len(dates) != len(y) + horizon
        or len(scheduled) != len(dates)
    ):
        raise ValueError("Нужны история от 56 дней и полный календарь")

    def features(i, history):
        return [
            dates[i].weekday(),
            scheduled[i],
            history[i - 1],
            history[i - 7],
            np.mean(history[i - 14 : i]),
        ]

    train = np.array([features(i, y) for i in range(14, len(y))], dtype=float)
    model = lgb.train(
        {
            "objective": "regression",
            "num_leaves": 8,
            "min_data_in_leaf": 5,
            "num_threads": 1,
            "seed": 7,
            "verbosity": -1,
            "deterministic": True,
            "force_col_wise": True,
        },
        lgb.Dataset(train, label=y[14:]),
        num_boost_round=45,
    )
    history = y.tolist()
    for i in range(len(y), len(dates)):
        estimate = model.predict(
            np.array([features(i, history)], dtype=float), num_threads=1
        )[0]
        history.append(max(0, float(estimate)))
    return np.array(history[len(y) :])


def demo():
    dates = pd.date_range("2024-01-01", periods=210)
    rng = np.random.default_rng(42)
    promo = (np.arange(len(dates)) % 19 < 4).astype(int)
    orders = np.array(
        20 + 5 * (dates.weekday >= 5) + 12 * promo + rng.normal(0, 1, len(dates))
    ).round()
    y = orders[:-14]
    pred = predict(y, dates, promo)
    baseline = forecast_ewma_same_dow(
        pd.DataFrame({"date": dates[:-14], "orders": y}), 14, dates[-14:]
    )

    def mae(values):
        return round(float(np.abs(values - orders[-14:]).mean()), 2)

    return {
        "days": len(pred),
        "mae_tree": mae(pred),
        "mae_ewma": mae(baseline),
        "sparse_rate": round(float(forecast_croston_sba([0, 5, 0, 5], 1)[0]), 3),
    }
