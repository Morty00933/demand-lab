from decimal import Decimal


def classify_clients(rows):
    """Rank complete positive net volumes; crossing item stays in its start class."""
    ranked = sorted(
        (r for r in rows if r["quantity_complete"] and r["abc_kg"] > 0),
        key=lambda r: (-r["abc_kg"], r["id"]),
    )
    total = sum((r["abc_kg"] for r in ranked), Decimal(0))
    cumulative = Decimal(0)
    for row in ranked:
        before = cumulative / total
        row.update(
            abc_class="A"
            if before < Decimal("0.8")
            else "B"
            if before < Decimal("0.95")
            else "C",
            share=float(row["abc_kg"] / total),
            cumulative_share_before=float(before),
            classification_reason=None,
        )
        cumulative += row["abc_kg"]
    return total


def accuracy_from_wape(wape_percent):
    if wape_percent is None:
        return None
    return max(0.0, min(100.0, 100.0 - wape_percent))


def accuracy_from_totals(prediction, fact):
    if prediction is None or fact is None or fact <= 0:
        return None
    return accuracy_from_wape(100 * abs(prediction - fact) / fact)


def demo():
    rows = [
        {"id": k, "abc_kg": Decimal(v), "quantity_complete": k != "E"}
        for k, v in zip("ABCDE", [70, 15, 12, 3, 200])
    ]
    total = classify_clients(rows)
    return {
        "classes": {x["id"]: x.get("abc_class") for x in rows},
        "known_kg": int(total),
        "accuracy_pct": accuracy_from_totals(92, float(total)),
    }
