import unittest
from datetime import date, timedelta

import numpy as np
import pandas as pd

from lab import (
    accounts,
    annual,
    dashboard,
    episodes,
    factors,
    inventory,
    promo,
    schedule,
    short_term,
    weather,
)


class ForecastTests(unittest.TestCase):
    def test_unobserved_values_do_not_enter_forecast(self):
        frame = pd.DataFrame(
            {
                "series_id": ["A", "A"],
                "week_start": ["2023-01-09", "2024-01-01"],
                "value": [900, 12],
                "target_observed": ["false", "true"],
            }
        )
        result, _ = annual.forecast_lag52_math(
            frame, frame.head(1), annual.RunContext("2024-01-07")
        )
        self.assertEqual(result.forecast_value.tolist(), [12] * 52)

    def test_calendar(self):
        result = annual.demo()
        self.assertEqual(result["rows"], 104)
        self.assertEqual(
            result["sources"],
            {"no_history_zero": 52, "observed_13w_median": 1, "observed_lag52": 51},
        )

    def test_future_rejected(self):
        frame = pd.DataFrame(
            {"series_id": ["A"], "week_start": ["2024-01-08"], "value": [100]}
        )
        with self.assertRaisesRegex(ValueError, "after as_of"):
            annual.forecast_lag52_math(frame, frame, annual.RunContext("2024-01-07"))

    def test_partial_week(self):
        frame = pd.DataFrame(
            {"series_id": ["A"], "week_start": ["2024-01-01"], "value": [3]}
        )
        with self.assertRaisesRegex(ValueError, "воскресеньем"):
            annual.forecast_lag52_math(frame, frame, annual.RunContext("2024-01-04"))

    def test_missing_prediction(self):
        frame = pd.DataFrame(
            {
                "item_name": ["A", "A"],
                "date": ["2024-01-01", "2024-01-08"],
                "orders": [3, 7],
            }
        )
        metrics = annual.fa_by_sku(frame.head(1), frame, expected_grid=frame)
        self.assertAlmostEqual(annual.weighted_fa(metrics), 0.3)
        self.assertEqual(metrics.prediction_coverage.iloc[0], 0.5)

    def test_zero_actual(self):
        f = pd.DataFrame({"item_name": ["A"], "date": ["2024-01-01"], "orders": [0]})
        m = annual.fa_by_sku(f.assign(orders=10), f)
        self.assertTrue(np.isnan(annual.weighted_fa(m)))
        self.assertEqual(m.mae.iloc[0], 10)

    def test_duplicate(self):
        f = pd.DataFrame({"item_name": ["A"], "date": ["2024-01-01"], "orders": [5]})
        with self.assertRaises(ValueError):
            annual.fa_by_sku(pd.concat([f, f]), f)

    def test_ewma(self):
        dates = pd.date_range("2024-01-01", periods=21)
        df = pd.DataFrame({"date": dates[:14], "orders": list(range(7)) * 2})
        np.testing.assert_allclose(
            short_term.forecast_ewma_same_dow(df, 7, dates[14:]), range(7)
        )

    def test_tree(self):
        dates = pd.date_range("2024-01-01", periods=84)
        y = np.arange(70) % 7
        first = short_term.predict(y, dates, np.zeros(84))
        self.assertEqual(len(first), 14)
        self.assertTrue(np.isfinite(first).all() and (first >= 0).all())
        np.testing.assert_allclose(first, short_term.predict(y, dates, np.zeros(84)))

    def test_sparse(self):
        np.testing.assert_allclose(
            short_term.forecast_croston_sba([0, 5, 0, 5], 2), [2.375] * 2
        )

    def test_dashboard(self):
        self.assertEqual(len(dashboard.dataset("B")), 14)
        with self.assertRaises(ValueError):
            dashboard.dataset("X")

    def test_dashboard_grid_and_history(self):
        for key in "ABC":
            dates, actual, campaign = dashboard.series(key)
            periods = dashboard.report(key)
            rows = [r for period in reversed(periods) for r in period["rows"]]
            self.assertEqual(
                [r["day"] for r in rows], dates[-56:].strftime("%Y-%m-%d").tolist()
            )
            self.assertEqual(dashboard.dataset(key), dashboard.legacy(periods[0]))
            for period in periods:
                n = period["history"]
                self.assertEqual(period["cutoff"], str(dates[n - 1].date()))
                for j, profile in enumerate(period["profile"]):
                    sample = actual[:n][(dates[:n].weekday == j) & (campaign[:n] == 0)]
                    self.assertEqual(profile["count"], len(sample))
                    self.assertAlmostEqual(
                        profile["mean"], sample.mean(), delta=0.000051
                    )
                for i, row in enumerate(period["rows"]):
                    self.assertEqual(row["last"], actual[n - 7 + i % 7])
                    self.assertEqual(
                        row["average"],
                        round(float(actual[n - 28 + i % 7 : n : 7].mean()), 1),
                    )
                    self.assertEqual(row["promo"], bool(campaign[n + i]))
                    self.assertEqual(row["actual"], actual[n + i])
        latest = dashboard.dataset("B")
        self.assertEqual(sum(r["actual"] for r in latest), 444)
        self.assertAlmostEqual(sum(r["forecast"] for r in latest), 446.9)

    def test_future_orders_do_not_change_any_prediction(self):
        dates, actual, campaign = dashboard.series("A")
        first = dashboard.window(dates, actual, campaign, 154)
        changed = actual.copy()
        changed[154:] = 9999
        other = dashboard.window(dates, changed, campaign, 154)
        for a, b in zip(first["rows"], other["rows"], strict=True):
            self.assertNotEqual(a.pop("actual"), b.pop("actual"))
        self.assertEqual(first, other)

    def test_calendar_scenario_does_not_change_history(self):
        dates, actual, campaign = dashboard.series("B")
        w = dashboard.window(dates, actual, campaign, 196)
        campaign[196:] = 0
        regular = dashboard.window(dates, actual, campaign, 196)
        self.assertEqual(w["profile"], regular["profile"])
        self.assertTrue(any(r["forecast"] != r["without"] for r in w["rows"]))
        for a, b in zip(w["rows"], regular["rows"], strict=True):
            self.assertEqual(a["without"], b["forecast"])
            for key in ("actual", "ewma", "last", "average"):
                self.assertEqual(a[key], b[key])

    def test_shifted_promo_preserves_training_and_never_wraps(self):
        dates, actual, campaign = dashboard.series("B")
        campaign[196:] = 0
        campaign[[196, 209]] = 1
        w = dashboard.window(dates, actual, campaign, 196)
        campaign[196:] = 0
        campaign[197] = 1
        shifted = dashboard.window(dates, actual, campaign, 196)
        self.assertEqual(w["profile"], shifted["profile"])
        self.assertTrue(any(r["forecast"] != r["shifted"] for r in w["rows"]))
        for a, b in zip(w["rows"], shifted["rows"], strict=True):
            self.assertEqual(a["shifted"], b["forecast"])
            for key in ("actual", "ewma", "last", "average", "without"):
                self.assertEqual(a[key], b[key])

    def test_invalid_window(self):
        dates, actual, campaign = dashboard.series("A")
        for bad in (
            actual[:-1],
            np.append(actual[:-1], np.nan),
            np.append(actual[:-1], -1),
            np.append([1.5], actual[1:]),
        ):
            with self.assertRaises(ValueError):
                dashboard.window(dates, bad, campaign, 196)
        with self.assertRaises(ValueError):
            dashboard.window(dates.insert(4, dates[4]), actual, campaign, 196)
        with self.assertRaises(ValueError):
            dashboard.window(dates, actual, campaign[:-1], 196)

    def test_promo(self):
        self.assertEqual(promo.demo()["daily"], [10, 11, 32, 33, 34, 15, 16])

    def test_no_promo_support(self):
        y = np.ones((1, 21))
        raw = promo.predict_regimes(
            y, y * 0, np.ones((1, 7)), np.arange(28) % 7, 21, 21, np.ones((1, 7))
        )
        self.assertTrue(np.isnan(raw).all())


class PlanningTests(unittest.TestCase):
    def test_scope(self):
        a, b = factors.demo().values()
        self.assertTrue(a["weather"] and a["season"] and b["season"])
        self.assertFalse(b["weather"] or a["holiday"])

    def test_conflict(self):
        rules = pd.DataFrame(
            [["item", "A", "season", v] for v in [True, False]],
            columns=["scope_type", "scope_key", "factor", "enabled"],
        )
        with self.assertRaisesRegex(ValueError, "противоречивые"):
            factors.resolve_scope_flags(
                ["A"], rules, pd.DataFrame({"item_id": ["A"]}), {}
            )

    def test_abc(self):
        self.assertEqual(
            accounts.demo()["classes"], dict(zip("ABCDE", ["A", "A", "B", "C", None]))
        )
        self.assertIsNone(accounts.accuracy_from_totals(12, 0))

    def test_volume(self):
        x = schedule.demo()
        self.assertAlmostEqual(sum(x["days"]), x["weekly"])
        self.assertEqual(np.flatnonzero(x["days"]).tolist(), [1, 3])

    def test_unknown(self):
        self.assertEqual(schedule._daily_series({}, [1, 2], {1}), [0, None])

    def test_inventory(self):
        self.assertEqual(inventory.demo()["balances"], [20, 10, 40, 30, 20, 10, 0])

    def test_no_demand(self):
        d = date(2024, 1, 1)
        days = [d, d + timedelta(days=1)]
        ledger = inventory.Coverage(days, {"A": dict.fromkeys(days, 0)}, {"A": 1}, {})
        self.assertEqual(ledger.coverage("A", d), float("inf"))

    def test_weather(self):
        rows = weather.demo()
        self.assertEqual(rows[0]["precip_mm"], 0)
        self.assertIsNone(rows[1]["precip_mm"])
        with self.assertRaises(ValueError):
            weather.normalize({"time": ["2024-01-01"], "temperature_2m_mean": []})

    def test_frames(self):
        self.assertEqual(
            episodes.demo()["open_by_frame"], [True, True, True, True, False]
        )

    def test_duplicate_frame(self):
        model = episodes.FactorEpisodes()
        params = {
            "sequence": 1,
            "media_time": 1,
            "observed_at": 1,
            "observations": [({"mask": "missing"}, {})],
        }
        self.assertEqual(model.observe("A", **params), model.observe("A", **params))
        self.assertEqual(model.snapshot()["opened"], 1)
        with self.assertRaises(ValueError):
            model.observe("A", **{**params, "observations": []})
