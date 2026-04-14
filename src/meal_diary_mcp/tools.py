"""MCP tools — pure functions."""

from __future__ import annotations

import json
import re
from collections import Counter
from statistics import mean
from typing import Any

from pydantic import ValidationError

from . import nutrition
from .models import DayStructured, DiaryWeek
from .off_client import lookup_barcode
from .parsing import parse_diary_text as parse_diary_core
from .parsing import structure_meals as structure_meals_core

MAX_DIARY_BYTES = 512 * 1024


def _check_size(text: str) -> None:
    if len(text.encode("utf-8")) > MAX_DIARY_BYTES:
        msg = f"Input exceeds max size ({MAX_DIARY_BYTES} bytes). Split into smaller chunks."
        raise ValueError(msg)


def parse_diary_text(text: str, timezone: str = "UTC", locale: str = "en") -> dict[str, Any]:
    """Split free-form diary text into dated segments and raw lines.

    Args:
        text: Raw pasted diary.
        timezone: Hint for clients (stored in output).
        locale: Hint for future localization.
    """
    _check_size(text)
    return parse_diary_core(text, timezone=timezone, locale=locale)


def structure_meals(diary_text: str = "", segments_json: str = "") -> dict[str, Any]:
    """Map parsed lines to meal_type and item lists.

    Args:
        diary_text: Full raw diary if not using segments_json.
        segments_json: JSON from parse_diary_text (full object) or `{"segments":[...]}`.
    """
    if segments_json.strip():
        _check_size(segments_json)
        return structure_meals_core(diary_text="", segments_json=segments_json)
    _check_size(diary_text)
    return structure_meals_core(diary_text=diary_text, segments_json="")


def estimate_day_totals(structured_day_json: str) -> dict[str, Any]:
    """Estimate kcal + macros for one structured day (JSON string).

    Args:
        structured_day_json: JSON with `date` and `meals` (list of {meal_type, items[]}).
    """
    _check_size(structured_day_json)
    payload = json.loads(structured_day_json)
    days = payload.get("days") if isinstance(payload, dict) else None
    day = days[0] if isinstance(days, list) and days else payload
    return nutrition.estimate_day_from_structured(day)


def summarize_week(
    diary_text: str = "",
    structured_week_json: str = "",
) -> dict[str, Any]:
    """Aggregate ~7 days: averages, common items, simple streak notes.

    Args:
        diary_text: Multi-day pasted diary (preferred for weekly view).
        structured_week_json: Alternative JSON `{ "days": [ ... ] }` from structure_meals.
    """
    if not diary_text.strip() and not structured_week_json.strip():
        return {
            "ok": False,
            "error": "Provide diary_text or structured_week_json.",
            "markdown": "",
        }

    if structured_week_json.strip():
        _check_size(structured_week_json)
        payload = json.loads(structured_week_json)
        days = payload.get("days", [])
    else:
        _check_size(diary_text)
        sm = structure_meals_core(diary_text=diary_text, segments_json="")
        days = sm.get("days", [])

    if not days:
        return {"ok": False, "error": "No days found to summarize.", "markdown": ""}

    daily_estimates = nutrition.estimate_week_from_days(days)
    kcals = [d["total_kcal"] for d in daily_estimates if d["total_kcal"] > 0]
    proteins = [d["protein_g"] for d in daily_estimates]

    items_flat: list[str] = []
    for d in days:
        for m in d.get("meals", []):
            items_flat.extend(m.get("items", []))

    common = Counter(_normalize_item(t) for t in items_flat if t.strip()).most_common(8)

    kcal_line = (
        f"- **Avg kcal / day** (estimated): {mean(kcals):.0f}"
        if kcals
        else "- **Avg kcal / day**: n/a"
    )
    prot_line = (
        f"- **Avg protein g / day** (estimated): {mean(proteins):.1f}"
        if proteins
        else "- **Avg protein g / day**: n/a"
    )
    md_lines = [
        "### Week summary (estimate)",
        "",
        f"- **Days parsed**: {len(days)}",
        kcal_line,
        prot_line,
        "",
        "**Common items (text):**",
    ]
    for name, cnt in common:
        md_lines.append(f"- {name}: {cnt}x")
    md_lines.append("")
    md_lines.append(
        "_Estimates use bundled foods and optional Open Food Facts (when enabled) — not clinical._"
    )
    markdown = "\n".join(md_lines)

    return {
        "ok": True,
        "markdown": markdown,
        "json": {
            "day_count": len(days),
            "avg_kcal": round(mean(kcals), 1) if kcals else None,
            "avg_protein_g": round(mean(proteins), 1) if proteins else None,
            "common_items": [{"item": n, "count": c} for n, c in common],
            "daily": daily_estimates,
        },
    }


def _normalize_item(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"^\d+(\.\d+)?\s*", "", s)
    return s[:80]


def flag_patterns(
    structured_week_json: str = "",
    diary_text: str = "",
) -> dict[str, Any]:
    """Heuristic pattern flags: skipped breakfast, late eating, low protein, repetition.

    Args:
        structured_week_json: Output JSON from structure_meals (with days).
        diary_text: Alternative raw diary text.
    """
    if not structured_week_json.strip() and not diary_text.strip():
        return {
            "flags": [],
            "error": "Provide structured_week_json or diary_text.",
            "disclaimer": "Heuristic flags only — not medical advice.",
        }

    if structured_week_json.strip():
        payload = json.loads(structured_week_json)
        days = payload.get("days", [])
    else:
        _check_size(diary_text)
        days = structure_meals_core(diary_text=diary_text, segments_json="").get("days", [])

    flags: list[dict[str, Any]] = []

    for d in days:
        date = d.get("date", "")
        meals = d.get("meals", [])
        types = {m.get("meal_type") for m in meals}
        if "breakfast" not in types and any(m.get("meal_type") == "lunch" for m in meals):
            flags.append(
                {
                    "id": "skipped_breakfast",
                    "severity": "info",
                    "date": date,
                    "explanation": "No explicit breakfast segment before lunch.",
                }
            )
        for m in meals:
            t = (m.get("time_local") or "").lower()
            late = "pm" in t or t.startswith(("21", "22", "23"))
            if late and m.get("meal_type") == "dinner":
                flags.append(
                    {
                        "id": "late_dinner_time",
                        "severity": "info",
                        "date": date,
                        "explanation": f"Dinner time looks late ({m.get('time_local')}).",
                    }
                )

    ests = nutrition.estimate_week_from_days(days)
    for e in ests:
        if e.get("protein_g", 0) < 40 and e.get("total_kcal", 0) > 200:
            pg = e.get("protein_g")
            flags.append(
                {
                    "id": "low_protein_day",
                    "severity": "warning",
                    "date": e.get("date"),
                    "explanation": f"Protein below ~40 g with meaningful kcal ({pg} g).",
                }
            )

    items: list[str] = []
    for d in days:
        for m in d.get("meals", []):
            items.extend(m.get("items", []))
    if items:
        mc = Counter(_normalize_item(i) for i in items).most_common(1)[0]
        if mc[1] >= len(items) * 0.5 and len(items) >= 4:
            flags.append(
                {
                    "id": "dominant_food",
                    "severity": "info",
                    "date": None,
                    "explanation": f"One food string appears often: '{mc[0]}' ({mc[1]} mentions).",
                }
            )

    return {
        "flags": flags,
        "disclaimer": "Heuristic flags only — not medical advice.",
    }


def lookup_product_barcode(barcode: str) -> dict[str, Any]:
    """Look up a packaged product by barcode via Open Food Facts (cached).

    Args:
        barcode: EAN/UPC digits.
    """
    return lookup_barcode(barcode)


def export_for_coach(rollup_json: str) -> dict[str, Any]:
    """Create a concise markdown summary for a coach from weekly/monthly rollup JSON.

    Args:
        rollup_json: Typically the `json` field from summarize_week or compatible object.
    """
    _check_size(rollup_json)
    payload = json.loads(rollup_json)
    md_parts = [
        "## Food diary export (non-clinical)",
        "",
        "This summary was generated from user-provided text. It is **not** a medical record.",
        "",
    ]
    if "daily" in payload:
        md_parts.append("### Daily estimated totals")
        md_parts.append("")
        for row in payload["daily"]:
            md_parts.append(
                f"- **{row.get('date')}**: ~{row.get('total_kcal')} kcal, "
                f"P {row.get('protein_g')} g / C {row.get('carbs_g')} g / F {row.get('fat_g')} g",
            )
        md_parts.append("")
    if "common_items" in payload:
        md_parts.append("### Common items")
        for c in payload.get("common_items", []):
            md_parts.append(f"- {c.get('item')}: {c.get('count')}x")
    return {"markdown": "\n".join(md_parts)}


def validate_diary_schema(diary_json: str) -> dict[str, Any]:
    """Validate user-supplied JSON against the server's diary schema.

    Args:
        diary_json: JSON string for `DiaryWeek` or single `DayStructured`.
    """
    _check_size(diary_json)
    try:
        data = json.loads(diary_json)
    except json.JSONDecodeError as exc:
        return {"ok": False, "errors": [f"Invalid JSON: {exc}"]}

    errors: list[str] = []
    try:
        if isinstance(data, dict) and "days" in data:
            DiaryWeek.model_validate(data)
        else:
            DayStructured.model_validate(data)
    except ValidationError as exc:
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", ()))
            errors.append(f"{loc}: {err.get('msg', 'validation error')}")
        return {"ok": False, "errors": errors}

    return {"ok": True, "errors": []}
