"""Nutrition estimation from reference table + fuzzy matching."""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz, process

from .off_client import estimate_line_from_off

_QTY_RE = re.compile(
    r"^(?P<n>\d+(?:\.\d+)?)\s*(?:x\s*)?(?P<rest>.+)$",
    re.I,
)

# Strip unit phrases: e.g. remainder "cans of milk" normalizes to "milk" for matching.
_UNIT_PREFIX_RE = re.compile(
    r"^(?:(?:can|cans|bottle|bottles|glass|glasses|cup|cups|mug|mugs|"
    r"slice|slices|piece|pieces|portion|portions|bar|bars)\s+of\s+"
    r"|(?:small|medium|large)\s+)",
    re.I,
)


def normalize_food_phrase(text: str) -> str:
    """
    Normalize free-text food lines for matching: lowercase, strip leading unit words
    (e.g. \"cans of\", \"glass of\"), collapse whitespace.
    """
    s = text.strip().lower()
    prev = None
    while prev != s:
        prev = s
        s = _UNIT_PREFIX_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


@lru_cache(maxsize=1)
def _load_reference() -> dict[str, Any]:
    data_path = Path(__file__).resolve().parent / "data" / "foods_reference.json"
    with data_path.open(encoding="utf-8") as f:
        return json.load(f)


def _foods_list() -> list[dict[str, Any]]:
    return list(_load_reference().get("foods", []))


def _best_match(line: str) -> tuple[dict[str, Any] | None, float]:
    line_clean = re.sub(r"^\d+\s*", "", line.strip().lower())
    line_clean = normalize_food_phrase(line_clean)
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


def _off_fallback_enabled() -> bool:
    v = os.getenv("MEAL_DIARY_OFF_SEARCH_FALLBACK", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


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
        if food is None and _off_fallback_enabled():
            q = normalize_food_phrase(rest) or rest.strip()
            if len(q) >= 2:
                off_row = estimate_line_from_off(mult, q, raw)
                if off_row:
                    total_kcal += float(off_row["kcal"])
                    protein += float(off_row["protein_g"])
                    carbs += float(off_row["carbs_g"])
                    fat += float(off_row["fat_g"])
                    breakdown.append(off_row)
                    assumptions.append(
                        f"{off_row['matched_id']}: {off_row['product_name']} "
                        f"({off_row['portion_g']:.0f} g) — Open Food Facts estimate",
                    )
                    continue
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
                "source": "local_reference",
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

    has_off = any(b.get("source") == "open_food_facts" for b in breakdown)
    conf = "medium"
    if unresolved:
        conf = "low"
    elif breakdown and not has_off and all((b.get("match_score") or 0) >= 80 for b in breakdown):
        conf = "high"

    out: dict[str, Any] = {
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
    if has_off:
        out["open_food_facts_fallback_used"] = True
    return out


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
