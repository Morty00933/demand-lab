import numpy as np


def divide(numerator, denominator, default=0):
    numerator, denominator = np.broadcast_arrays(numerator, denominator)
    out = np.full(numerator.shape, default, dtype=float)
    return np.divide(numerator, denominator, out=out, where=denominator != 0)


def predict_regimes(orders, actual_promo, scenarios, weekdays, stop, start, baseline):
    """Пустое значение означает, что остаётся базовый прогноз."""
    first = max(0, stop - 140)
    history = orders[:, first:stop]
    exposure = np.maximum.accumulate(orders[:, :stop] > 0, axis=1)[:, first:stop]
    observed_promo = actual_promo[:, first:stop]
    weights = 0.5 ** (np.arange(stop - first - 1, -1, -1) / 70)
    profiles = {}
    counts = {}
    levels = {}
    for regime in (0, 1):
        observed = exposure & (observed_promo == regime)
        positive = observed & (history > 0)
        counts[regime] = positive.sum(axis=1)
        levels[regime] = divide(
            (np.where(observed, history, 0) * weights).sum(axis=1),
            (observed * weights).sum(axis=1),
        )
        for weekday in range(7):
            matching = observed & (weekdays[first:stop] == weekday)
            enough = (matching & positive).sum(axis=1) >= 4
            mean = divide(
                (np.where(matching, history, 0) * weights).sum(axis=1),
                (matching * weights).sum(axis=1),
            )
            profiles[regime, weekday] = np.where(enough, mean, np.nan)

    contrast = (
        (counts[0] >= 12)
        & (counts[1] >= 12)
        & (levels[0] > 0)
        & (levels[1] >= 2.0 * levels[0])
    )
    future = np.full(baseline.shape, np.nan)
    for offset, weekday in enumerate(weekdays[start : start + baseline.shape[1]]):
        for regime in (0, 1):
            supported = (
                contrast
                & (scenarios[:, offset] == regime)
                & np.isfinite(baseline[:, offset])
            )
            future[supported, offset] = profiles[regime, weekday][supported]
    return future


def demo():
    days = np.arange(147)
    promo = (days[:140] // 7 % 2)[None, :]
    orders = 10 + 20 * promo + days[:140][None, :] % 7
    baseline = np.full((1, 7), 10.0)
    scenario = np.array([[0, 0, 1, 1, 1, 0, 0]])
    prediction = predict_regimes(orders, promo, scenario, days % 7, 140, 140, baseline)
    return {
        "daily": np.where(np.isnan(prediction), baseline, prediction)[0]
        .round(2)
        .tolist()
    }
