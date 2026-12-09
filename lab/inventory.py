from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, timedelta


@dataclass(frozen=True)
class SKU:
    cycle: int
    coef: float
    out_of_load: bool = False


_COVER_CAP = 400


@dataclass
class Batch:
    sku: str
    date_z: date
    kg: float
    arrival: date
    gp: float


@dataclass
class Coverage:
    """Остатки с учётом будущих выпусков."""

    horizon: list[date]
    forecast: dict[str, dict[date, float]]
    stock0: dict[str, float]
    skus: dict[str, SKU]
    placements: list[Batch] = field(default_factory=list)
    incoming: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._avg: dict[str, float] = {}
        self._fdays: dict[str, list[date]] = {}
        self._fpref: dict[str, list[float]] = {}
        n = len(self.horizon) or 1
        for sku, f in self.forecast.items():
            self._avg[sku] = sum(f.get(d, 0.0) for d in self.horizon) / n
            days = sorted(f)
            self._fdays[sku] = days
            pref, acc = [], 0.0
            for d in days:
                acc += f[d]
                pref.append(acc)
            self._fpref[sku] = pref

    def avg_daily(self, sku: str) -> float:
        return self._avg.get(sku, 0.0)

    def _demand_day(self, sku: str, day: date) -> float:
        """Прогноз отгрузки на конкретный день. Внутри горизонта — из прогноза, за горизонтом — среднее."""
        v = self.forecast.get(sku, {}).get(day)
        return v if v is not None else self._avg.get(sku, 0.0)

    def _demand_over(self, sku: str, from_date: date, days: float) -> float:
        """Кумулятивный прогноз за `days` дней ПОСЛЕ from_date (from_date+1 … +days), days может быть дробным."""
        full = math.floor(max(0.0, days))
        total = 0.0
        for k in range(1, full + 1):
            total += self._demand_day(sku, from_date + timedelta(days=k))
        frac = days - full
        if frac > 0:
            total += frac * self._demand_day(sku, from_date + timedelta(days=full + 1))
        return total

    def _consumed(self, sku: str, d: date) -> float:
        """Сумма прогноза за все дни ≤ d — через префиксные суммы (было O(n) на каждый вызов)."""
        days = self._fdays.get(sku)
        if not days:
            return 0.0
        i = bisect_right(days, d)
        return self._fpref[sku][i - 1] if i else 0.0

    def _arrived(self, sku: str, d: date) -> float:
        got = sum(z.gp for z in self.placements if z.sku == sku and z.arrival <= d)
        inc = self.incoming.get(sku)
        if inc:
            got += sum(gp for a, gp in inc.items() if a <= d)
        return got

    def balance(self, sku: str, d: date) -> float:
        return (
            self.stock0.get(sku, 0.0) + self._arrived(sku, d) - self._consumed(sku, d)
        )

    def coverage(self, sku: str, d: date) -> float:
        """Текущее покрытие: на сколько дней хватит остатка на дату d с учётом прогноза.
        КУМУЛЯТИВНО — списываем прогноз день за днём, пока остаток не исчерпается.
        0, если остаток ≤ 0; inf, если спроса нет."""
        stock = self.balance(sku, d)
        if stock <= 0:
            return 0.0
        avg = self._avg.get(sku, 0.0)
        if avg <= 0:
            return float("inf")
        days = 0.0
        for k in range(1, _COVER_CAP + 1):
            dem = self._demand_day(sku, d + timedelta(days=k))
            if dem == 0:
                days += 1
                continue
            if stock >= dem:
                stock -= dem
                days += 1.0
            else:
                return days + stock / dem
        return days

    def make_batch(self, sku_name: str, date_z: date, kg: float) -> Batch:
        s = self.skus[sku_name]
        return Batch(
            sku=sku_name,
            date_z=date_z,
            kg=kg,
            arrival=date_z + timedelta(days=s.cycle),
            gp=kg * s.coef,
        )

    def add(self, z: Batch) -> None:
        self.placements.append(z)

    def load_on(self, d: date) -> float:
        """Суммарный объём закладки камеры в день d (без позиций «вне расчёта загрузки»)."""
        return sum(
            z.kg
            for z in self.placements
            if z.date_z == d and not self.skus[z.sku].out_of_load
        )

    def placed_kg(self, sku: str, d: date) -> float:
        """Объём закладки конкретного SKU в день d."""
        return sum(z.kg for z in self.placements if z.sku == sku and z.date_z == d)

    def gp_to_reach(self, sku: str, arrival: date, target_days: float) -> float:
        """Сколько ГП нужно к дате arrival, чтобы покрытие(arrival) ≈ target_days (кумулятивно).
        Нужный остаток = прогноз за target_days дней от arrival; ГП = он − остаток(arrival). Может быть ≤0."""
        return self._demand_over(sku, arrival, target_days) - self.balance(sku, arrival)

    def gp_room(self, sku: str, from_date: date, cap_days: float) -> float:
        """Максимум ГП, который можно ДОБАВИТЬ начиная с from_date, не подняв покрытие выше cap_days
        НИ НА ОДИН будущий день. Добавка g поднимает остаток на g для всех d≥from_date; покрытие(d) не
        превысит cap_days ⇔ остаток(d)+g ≤ спрос_за_cap_days(d) → g ≤ min_d(demand_over(d,cap) − остаток(d)).

        Приходы этого SKU собираем ОДИН раз, а не через balance() на каждый день (было O(дни × закладки))."""
        future = [d for d in self.horizon if d >= from_date]
        if not future:
            return 0.0
        arr = [(z.arrival, z.gp) for z in self.placements if z.sku == sku] + list(
            self.incoming.get(sku, {}).items()
        )
        base = self.stock0.get(sku, 0.0)
        best = None
        for d in future:
            got = 0.0
            for a, gp in arr:
                if a <= d:
                    got += gp
            ost = base + got - self._consumed(sku, d)
            v = self._demand_over(sku, d, cap_days) - ost
            if best is None or v < best:
                best = v
        return best if best is not None else 0.0


def demo():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(7)]
    ledger = Coverage(
        days, {"A": dict.fromkeys(days, 10.0)}, {"A": 30.0}, {"A": SKU(2, 0.8)}
    )
    ledger.add(ledger.make_batch("A", days[0], 50))
    return {
        "balances": [ledger.balance("A", d) for d in days],
        "cover_at_arrival": ledger.coverage("A", days[2]),
    }
