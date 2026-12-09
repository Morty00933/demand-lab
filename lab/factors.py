import pandas as pd

_SCOPE_FACTORS = ("season", "holiday", "weather")


def canonicalize_category_map(cmap: pd.DataFrame) -> pd.DataFrame:
    """Проверить и канонизировать карту SKU -> подкатегория -> категория.

    Пустые значения могут дополняться из другой строки того же SKU. Два разных непустых
    значения одного поля — ошибка НСИ: выбирать первое/последнее опасно, потому что от порядка
    строк начинал зависеть применённый коэффициент. Также подкатегория обязана принадлежать
    ровно одной категории, а имя товара — ровно одному ``item_id``.
    """
    if cmap is None or "item_id" not in cmap.columns:
        raise ValueError("карта категорий должна содержать item_id")
    cols = [c for c in ("item_name", "category", "subcategory") if c in cmap.columns]
    out = cmap[["item_id", *cols]].copy()
    out["item_id"] = out["item_id"].astype("string").str.strip()
    out = out.dropna(subset=["item_id"])
    out = out[out["item_id"].ne("")]
    if not cols:
        return (
            out[["item_id"]]
            .drop_duplicates()
            .sort_values("item_id")
            .reset_index(drop=True)
        )
    for col in cols:
        out[col] = out[col].astype("string").str.strip().replace("", pd.NA)

    conflicts = []
    for col in cols:
        counts = out.dropna(subset=[col]).groupby("item_id")[col].nunique(dropna=True)
        bad = counts[counts.gt(1)].index.astype(str).tolist()
        if bad:
            conflicts.append(f"{col}: {', '.join(bad[:5])}")
    if conflicts:
        raise ValueError("неоднозначная карта SKU: " + "; ".join(conflicts))

    if "item_name" in cols:
        name_counts = (
            out.dropna(subset=["item_name"]).groupby("item_name")["item_id"].nunique()
        )
        bad_names = name_counts[name_counts.gt(1)].index.astype(str).tolist()
        if bad_names:
            raise ValueError(
                "одно имя товара связано с несколькими item_id: "
                + ", ".join(bad_names[:5])
            )
    if {"subcategory", "category"}.issubset(cols):
        pairs = out.dropna(subset=["subcategory", "category"])
        sub_counts = pairs.groupby("subcategory")["category"].nunique()
        bad_subs = sub_counts[sub_counts.gt(1)].index.astype(str).tolist()
        if bad_subs:
            raise ValueError(
                "подкатегория связана с несколькими категориями: "
                + ", ".join(bad_subs[:5])
            )

    def _one_value(series: pd.Series):
        values = series.dropna().drop_duplicates().sort_values(kind="stable")
        return values.iloc[0] if len(values) else pd.NA

    canonical = out.groupby("item_id", sort=True, as_index=False).agg(
        {col: _one_value for col in cols}
    )
    return canonical[["item_id", *cols]]


def _parse_scope_enabled(values: pd.Series) -> pd.Series:
    """Строго разобрать флаг enabled из БД, CSV или API."""
    text_values = values.astype("string").str.strip().str.lower()
    true_values = text_values.isin({"1", "1.0", "true", "t", "yes", "y", "да"})
    false_values = text_values.isin({"0", "0.0", "false", "f", "no", "n", "нет"})
    invalid = ~(true_values | false_values)
    if invalid.any():
        sample = values.loc[invalid].astype("string").fillna("<NULL>").head(5).tolist()
        raise ValueError(
            "enabled содержит пустые или недопустимые значения: "
            + ", ".join(map(str, sample))
        )
    return true_values.astype(bool)


def resolve_scope_flags(
    item_ids, scope: pd.DataFrame, cmap: pd.DataFrame | None, apply: dict
) -> pd.DataFrame:
    """item_id -> эффективное вкл/выкл по факторам season/holiday/weather.

    Приоритет (сильный перекрывает слабый): item-factor > item-'all' >
    subcat-factor > subcat-'all' > cat-factor > cat-'all' > глобальный тумблер
    (apply). factor='all'
    действует на все три фактора, специфичный ряд того же уровня — сильнее.
    src_<f>=True — решение принято правилом scope (для метки 'off-scope')."""
    items = pd.Index(pd.unique(pd.Series(item_ids).astype(str)), name="item_id")
    if cmap is None:
        raise ValueError("Нужен справочник товаров")
    cm = canonicalize_category_map(cmap).astype({"item_id": str}).set_index("item_id")
    sub_of = cm["subcategory"] if "subcategory" in cm else pd.Series(dtype=object)
    cat_of = cm["category"] if "category" in cm else pd.Series(dtype=object)
    sc = scope.copy()
    for c in ("scope_type", "scope_key", "factor"):
        sc[c] = sc[c].astype(str).str.strip()
    sc["factor"] = sc["factor"].str.lower()
    bad_types = sorted(set(sc["scope_type"]) - {"cat", "subcat", "item"})
    bad_factors = sorted(set(sc["factor"]) - {"all", *_SCOPE_FACTORS})
    if bad_types or bad_factors:
        raise ValueError(
            "неизвестные правила коэффициентов: "
            f"scope_type={bad_types or '-'}, factor={bad_factors or '-'}"
        )
    sc["enabled"] = _parse_scope_enabled(sc["enabled"])
    rule_keys = ["scope_type", "scope_key", "factor"]
    conflict = sc.groupby(rule_keys)["enabled"].nunique()
    conflict = conflict[conflict.gt(1)]
    if not conflict.empty:
        keys = ["/".join(map(str, idx)) for idx in conflict.index[:5]]
        raise ValueError("противоречивые правила коэффициентов: " + ", ".join(keys))
    # Полные дубли равнозначны; сортировка делает результат независимым от порядка входа.
    sc = sc.sort_values(rule_keys).drop_duplicates(rule_keys, keep="first")

    def _rules(stype: str, factor: str) -> pd.Series:  # scope_key -> enabled
        m = sc[(sc["scope_type"] == stype) & (sc["factor"] == factor)]
        return m.set_index("scope_key")["enabled"]

    ser = items.to_series()
    isub = ser.map(sub_of)  # подкат item'а; NaN -> subcat-правила не матчатся
    icat = ser.map(cat_of)
    res = pd.DataFrame(index=items)
    for f in _SCOPE_FACTORS:
        eff = pd.Series(bool(apply.get(f, True)), index=items)
        src = pd.Series(False, index=items)
        # от слабого к сильному: каждый следующий уровень перекрывает предыдущий
        for vals in (
            icat.map(_rules("cat", "all")),
            icat.map(_rules("cat", f)),
            isub.map(_rules("subcat", "all")),
            isub.map(_rules("subcat", f)),
            ser.map(_rules("item", "all")),
            ser.map(_rules("item", f)),
        ):
            hit = vals.notna()
            # ``vals`` может быть nullable/object Series после map. Приводим к обычному
            # bool-массиву до присваивания, иначе pandas 2.2 предупреждает о несовместимом
            # dtype, а будущая версия будет падать на том же корректном правиле.
            eff.loc[hit] = vals.loc[hit].to_numpy(dtype=bool)
            src.loc[hit] = True
        res[f] = eff
        res["src_" + f] = src
    return res


def demo():
    catalog = pd.DataFrame(
        {"item_id": ["A", "B"], "category": ["C", "C"], "subcategory": ["G", "G"]}
    )
    rules = pd.DataFrame(
        [
            ("cat", "C", "all", False),
            ("subcat", "G", "season", True),
            ("item", "A", "weather", True),
        ],
        columns=["scope_type", "scope_key", "factor", "enabled"],
    )
    enabled = resolve_scope_flags(["A", "B"], rules, catalog, {})
    return enabled[list(_SCOPE_FACTORS)].to_dict("index")
