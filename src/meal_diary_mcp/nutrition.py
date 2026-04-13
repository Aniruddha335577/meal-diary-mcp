"""Nutrition estimation from reference table + fuzzy matching."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz, process

_QTY_RE = re.compile(
    r"^(?P<n>\d+(?:\.\d+)?)\s*(?:x\s*)?(?P<rest>.+)$",
    re.I,
)


@lru_cache(maxsize=1)
def _load_reference() -> dict[str, Any]:
    data_path = Path(__file__).resolve().parent / "data" / "foods_reference.json"
    with data_path.open(encoding="utf-8") as f:
        return json.load(f)


def _foods_list() -> list[dict[str, Any]]:
    return list(_load_reference().get("foods", []))


def _best_match(line: str) -> tuple[dict[str, Any] | None, float]:
    line_clean = re.sub(r"^\d+\s*", "", line.strip().lower())
    foods = _foods_list()
    if not foods:
        return None, 0.0
    alias_map: list[tuple[str, dict[str, Any]]] = []
    for food in foods:
        for a in food.get("aliases", []):
            alias_map.append((a.lower(), food))
    choices = [a for a, _ in alias_map]
    match = process.extractOne(line_clean, choices, scorer=fuzz.token_sort_ratio)
    if not match:
        return None, 0.0
    name, score, _ = match
    if score < 55:
        return None, float(score)
    food = next(f for a, f in alias_map if a == name)
    return food, float(score)


def _parse_quantity(line: str) -> tuple[float, str]:
    """Return (multiplier, remainder text)."""
    m = _QTY_RE.match(line.strip())
    if m:
        try:
            n = float(m.group("n"))
            return max(0.0, n), m.group("rest").strip()
        except ValueError:
            pass
    return 1.0, line.strip()


def estimate_items(lines: list[str]) -> dict[str, Any]:
    """Estimate nutrition for a flat list of item lines."""
    total_kcal = 0.0
    protein = 0.0
    carbs = 0.0
    fat = 0.0
    assumptions: list[str] = []
    unresolved: list[str] = []
    breakdown: list[dict[str, Any]] = []

    ref = _load_reference()
    ver = ref.get("version", "unknown")

    for raw in lines:
        if not raw.strip():
            continue
        mult, rest = _parse_quantity(raw)
        food, score = _best_match(rest)
        if food is None:
            unresolved.append(raw)
            continue
        portion_g = float(food["default_portion_g"]) * mult
        factor = portion_g / 100.0
        kcal = float(food["kcal_per_100g"]) * factor
        p = float(food["protein_g"]) * factor
        c = float(food["carbs_g"]) * factor
        f_ = float(food["fat_g"]) * factor
        total_kcal += kcal
        protein += p
        carbs += c
        fat += f_
        breakdown.append(
            {
                "raw": raw,
                "matched_id": food["id"],
                "match_score": round(score, 1),
                "portion_g": round(portion_g, 1),
                "kcal": round(kcal, 1),
                "protein_g": round(p, 1),
                "carbs_g": round(c, 1),
                "fat_g": round(f_, 1),
            }
        )
        assumptions.append(
            f"{food['id']}: {portion_g:.0f} g basis — {food.get('source_note', '')}",
        )

    conf = "medium"
    if unresolved:
        conf = "low"
    elif breakdown and all(b["match_score"] >= 80 for b in breakdown):
        conf = "high"

    return {
        "reference_version": ver,
        "total_kcal": round(total_kcal, 1),
        "protein_g": round(protein, 1),
        "carbs_g": round(carbs, 1),
        "fat_g": round(fat, 1),
        "assumptions": assumptions[:50],
        "unresolved_items": unresolved,
        "breakdown": breakdown,
        "estimate_confidence": conf,
        "disclaimer": "Educational estimate only — not medical or clinical nutrition.",
    }


def estimate_day_from_structured(day: dict[str, Any]) -> dict[str, Any]:
    """Estimate totals for one structured day dict with `meals` list."""
    lines: list[str] = []
    for meal in day.get("meals", []):
        for it in meal.get("items", []):
            lines.append(it)
    est = estimate_items(lines)
    est["date"] = day.get("date", "")
    return est


def estimate_week_from_days(days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [estimate_day_from_structured(d) for d in days]
