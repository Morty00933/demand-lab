"""Leak-safe prior-year mathematical challenger for a 52-week horizon."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class RunContext:
    as_of: str


@dataclass(frozen=True)
class Lag52MathConfig:
    fallback_observed_weeks: int = 13

    def __post_init__(self) -> None:
        if self.fallback_observed_weeks < 1:
            raise ValueError("fallback_observed_weeks must be positive")


def forecast_lag52_math(
    history: pd.DataFrame,
    scope: pd.DataFrame,
    context: RunContext,
    *,
    config: Lag52MathConfig | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return exact scope×52 ForecastFrame and its numeric waterfall.

    Missing source weeks are *unknown*, not zero.  They use the median of the
    last observed values, explicitly labelled as a fallback.
    """

    config = config or Lag52MathConfig()
    required_history = {"series_id", "week_start", "value"}
    required_scope = {"series_id"}
    if missing := required_history - set(history.columns):
        raise ValueError(f"history misses columns: {sorted(missing)}")
    if missing := required_scope - set(scope.columns):
        raise ValueError(f"scope misses columns: {sorted(missing)}")
    as_of = pd.Timestamp(context.as_of).normalize()
    if pd.isna(as_of) or as_of.weekday() != 6:
        raise ValueError("Дата среза должна быть воскресеньем")
    for frame in (scope, history):
        if (
            frame.series_id.isna().any()
            or frame.series_id.astype(str).str.strip().eq("").any()
        ):
            raise ValueError("Пустой идентификатор ряда")
    clean = history[sorted(required_history)].copy()
    clean["series_id"] = clean["series_id"].astype(str)
    clean["week_start"] = pd.to_datetime(
        clean["week_start"], errors="raise"
    ).dt.normalize()
    if clean["week_start"].gt(as_of).any():
        raise ValueError("history contains rows after as_of")
    if clean.week_start.isna().any() or clean.week_start.dt.weekday.ne(0).any():
        raise ValueError("Нужны даты начала недель по понедельникам")
    if clean.duplicated(["series_id", "week_start"]).any():
        raise ValueError("Повтор недели в истории")
    if "target_observed" in history:
        clean = clean.loc[observed_mask(history)].copy()
    clean["value"] = pd.to_numeric(clean["value"], errors="raise")
    if clean["value"].lt(0).any() or not np.isfinite(clean["value"]).all():
        raise ValueError("history values must be finite and nonnegative")
    clean = (
        clean.groupby(["series_id", "week_start"], as_index=False, observed=True)[
            "value"
        ]
        .sum()
        .sort_values(["series_id", "week_start"])
    )
    identities = scope["series_id"].dropna().astype(str).drop_duplicates().sort_values()
    future = pd.DataFrame(
        {
            "week_start": pd.date_range(
                as_of + pd.Timedelta(days=1), periods=52, freq="W-MON"
            )
        }
    )
    grid = pd.DataFrame({"series_id": identities}).merge(future, how="cross")
    grid["source_week"] = grid["week_start"] - pd.Timedelta(days=364)
    lag = clean.rename(
        columns={"week_start": "source_week", "value": "prior_year_value"}
    )
    grid = grid.merge(lag, on=["series_id", "source_week"], how="left")
    fallback = (
        clean.groupby("series_id", observed=True)
        .tail(config.fallback_observed_weeks)
        .groupby("series_id", observed=True)["value"]
        .median()
        .rename("fallback_value")
    )
    grid = grid.merge(fallback, on="series_id", how="left")
    grid["fallback_value"] = grid["fallback_value"].fillna(0.0)
    has_lag = grid["prior_year_value"].notna()
    grid["forecast_value"] = grid["prior_year_value"].where(
        has_lag, grid["fallback_value"]
    )
    grid["fallback_level"] = np.where(
        has_lag, "observed_lag52", f"observed_{config.fallback_observed_weeks}w_median"
    )
    no_history = ~grid["series_id"].isin(set(clean["series_id"]))
    grid.loc[no_history, "fallback_level"] = "no_history_zero"
    grid["data_status"] = np.where(
        has_lag, "prior_year_source_observed", "prior_year_source_unknown_fallback"
    )
    grid.loc[no_history, "data_status"] = "history_absent_explicit_zero_fallback"
    grid["cluster_id"] = "NETWORK"
    forecast = grid.copy()
    components = []
    for name, column, mode in (
        ("prior_year_value", "prior_year_value", "source_observed_or_unknown"),
        (
            f"fallback_{config.fallback_observed_weeks}w_median",
            "fallback_value",
            "observed_history_only",
        ),
        ("forecast", "forecast_value", "selected_final"),
    ):
        part = grid[["series_id", "cluster_id", "week_start", column]].copy()
        part = part.rename(columns={column: "component_value"})
        part["component_name"] = name
        part["component_mode"] = mode
        components.append(part)
    explain = pd.concat(components, ignore_index=True)[
        [
            "series_id",
            "cluster_id",
            "week_start",
            "component_name",
            "component_value",
            "component_mode",
        ]
    ]
    return forecast, explain


def observed_mask(frame, value_col="value"):
    """Подтверждённый факт; строки false/0 не считаются истиной."""
    if "target_observed" not in frame:
        return frame[value_col].notna()
    text = frame["target_observed"].astype("string").str.strip().str.lower()
    yes = text.isin({"1", "true", "t", "yes", "y", "да"})
    no = text.isin({"0", "false", "f", "no", "n", "нет"})
    missing = frame["target_observed"].isna() | text.eq("")
    if (~(yes | no | missing)).any():
        raise ValueError("target_observed содержит недопустимые значения")
    return yes


def nonnegative_values(values, *, label):
    """NULL остаётся неизвестным; ошибки и бесконечности не скрываются."""
    numeric = pd.to_numeric(values, errors="coerce")
    invalid = values.notna() & numeric.isna()
    if (
        invalid.any()
        or numeric.lt(0).any()
        or not np.isfinite(numeric.dropna().to_numpy(float)).all()
    ):
        raise ValueError(
            f"{label}: допустимы только неотрицательные конечные числа или NULL"
        )
    return numeric


def validated_daily_frame(
    frame, value_column=None, *, label="frame", keys=("item_name", "date")
):
    """Проверить дневной grain, не смешивая неизвестные значения с нулём."""
    required = set(keys) | ({value_column} if value_column else set())
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{label}: отсутствуют колонки {sorted(missing)}")
    out = frame.copy()
    out["date"] = pd.to_datetime(out["date"], errors="raise")
    if out[list(keys)].isna().any().any():
        raise ValueError(f"{label}: пустые ключи")
    if out["item_name"].astype(str).str.strip().eq("").any():
        raise ValueError(f"{label}: пустой item_name")
    if not out["date"].eq(out["date"].dt.normalize()).all():
        raise ValueError(f"{label}: ожидаются даты без времени")
    if out.duplicated(list(keys), keep=False).any():
        raise ValueError(f"{label}: дубли {list(keys)}")
    if value_column:
        out[value_column] = nonnegative_values(
            out[value_column], label=f"{label}.{value_column}"
        )
    return out


def fa_by_sku(
    pred: pd.DataFrame,
    fact: pd.DataFrame,
    pred_col: str = "orders",
    *,
    expected_grid: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """FA по SKU: сначала ошибка каждой даты, затем агрегация.

    Для полной проверки передаётся обязательная сетка. Без неё сетку задаёт факт.
    Пропуск прогноза равен нулю в метрике и снижает покрытие.
    """
    required_pred = {"item_name", "date", pred_col}
    required_fact = {"item_name", "date", "orders"}
    missing_pred = required_pred.difference(pred.columns)
    missing_fact = required_fact.difference(fact.columns)
    if missing_pred or missing_fact:
        raise ValueError(
            "fa_by_sku требует item_name/date и значения; "
            f"нет в прогнозе: {sorted(missing_pred)}, в факте: {sorted(missing_fact)}"
        )
    # В прогнозе и факте колонка часто одинаково называется ``orders``.
    # Переименовываем значения до merge, иначе pandas создаёт orders_x/orders_y,
    # а последующий расчёт обращается к уже несуществующей колонке orders.
    p = (
        pred[["item_name", "date", pred_col]]
        .copy()
        .rename(columns={pred_col: "_forecast_value"})
    )
    fact_columns = ["item_name", "date", "orders"]
    if "target_observed" in fact:
        fact_columns.append("target_observed")
    f = fact[fact_columns].copy().rename(columns={"orders": "_actual_value"})
    p = validated_daily_frame(p, "_forecast_value", label="predictions")
    f = validated_daily_frame(f, "_actual_value", label="actual")
    f["_actual_value"] = f["_actual_value"].where(observed_mask(f, "_actual_value"))
    if expected_grid is not None:
        grid = validated_daily_frame(
            expected_grid[["item_name", "date"]], label="expected_grid"
        )
        for label, frame in (("actual", f), ("predictions", p)):
            outside = frame.merge(
                grid, on=["item_name", "date"], how="left", indicator=True
            )
            if outside["_merge"].eq("left_only").any():
                raise ValueError(f"{label}: строки вне обязательной сетки")
        f = grid.merge(f, on=["item_name", "date"], how="left", validate="one_to_one")
    daily = f.merge(p, on=["item_name", "date"], how="left", validate="one_to_one")
    daily["actual_observed"] = daily["_actual_value"].notna()
    daily["prediction_observed"] = daily["_forecast_value"].notna()
    daily["_forecast_value"] = daily["_forecast_value"].fillna(0.0)
    daily["_forecast_metric"] = daily["_forecast_value"].where(daily["actual_observed"])
    daily["absolute_error"] = (
        (daily["_forecast_value"] - daily["_actual_value"])
        .abs()
        .where(daily["actual_observed"])
    )
    result = daily.groupby("item_name", as_index=False).agg(
        pred=("_forecast_metric", lambda values: values.sum(min_count=1)),
        fact=("_actual_value", lambda values: values.sum(min_count=1)),
        absolute_error=("absolute_error", "sum"),
        mae=("absolute_error", "mean"),
        actual_coverage=("actual_observed", "mean"),
        prediction_coverage=("prediction_observed", "mean"),
    )
    denominator = result["fact"].replace(0, np.nan)
    result["fa"] = (1.0 - result["absolute_error"] / denominator).clip(lower=0.0)
    result["wape"] = result["absolute_error"] / denominator
    result["bias"] = (result["pred"] - result["fact"]) / denominator
    return result


def weighted_fa(metrics: pd.DataFrame) -> float:
    """Общий FA для результата ``fa_by_sku``.

    Важно: клип применяется один раз после суммирования ошибок всех SKU. Если
    сначала обрезать отрицательный FA каждого SKU, а затем усреднить, сильная
    ошибка одного товара будет потеряна и общий результат станет оптимистичным.
    """
    if metrics.empty or float(metrics["fact"].sum()) <= 0:
        return float("nan")
    fact = float(pd.to_numeric(metrics["fact"], errors="coerce").sum())
    error = float(pd.to_numeric(metrics["absolute_error"], errors="coerce").sum())
    return max(0.0, 1.0 - error / fact)


def demo():
    past = pd.date_range("2023-01-02", periods=52, freq="W-MON")
    history = pd.DataFrame(
        {"series_id": "A", "week_start": past, "value": 10 + np.arange(52) % 4}
    ).iloc[1:]
    pred, _ = forecast_lag52_math(
        history, pd.DataFrame({"series_id": ["A", "B"]}), RunContext("2023-12-31")
    )
    grid = pred.rename(
        columns={
            "series_id": "item_name",
            "week_start": "date",
            "forecast_value": "orders",
        }
    )[["item_name", "date", "orders"]]
    actual = grid[["item_name", "date"]].copy()
    actual["orders"] = np.where(
        actual.item_name == "A", 11 + np.arange(len(grid)) % 4, 2
    )
    scores = fa_by_sku(grid, actual, expected_grid=grid)
    return {
        "rows": len(grid),
        "FA": round(weighted_fa(scores), 4),
        "sources": pred.fallback_level.value_counts().to_dict(),
    }
