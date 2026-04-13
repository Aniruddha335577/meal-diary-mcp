"""Parse unstructured diary text into dated segments and meal blocks."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

from dateutil import parser as date_parser

DATE_HEADER_PATTERNS = [
    re.compile(
        r"^(?P<d>\d{4}-\d{2}-\d{2})\s*[:\-]?\s*$",
        re.I,
    ),
    re.compile(
        r"^(?P<d>\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)\s*[:\-]?\s*$",
        re.I,
    ),
    re.compile(
        r"^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*[,\s]+"
        r"(?P<d>\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{2,4})"
        r"\s*$",
        re.I,
    ),
]

MEAL_LEADER = re.compile(
    r"^(breakfast|lunch|dinner|snack|tea|brunch)\s*[:\-]\s*(.*)$",
    re.I,
)

TIME_INLINE = re.compile(r"\b(\d{1,2}:\d{2}\s*(?:am|pm)?)\b", re.I)


def _default_reference_date() -> date:
    return date.today()


def _parse_date_token(token: str, default: date) -> date | None:
    token = token.strip()
    if not token:
        return None
    try:
        dt = date_parser.parse(token, default=datetime(default.year, default.month, default.day))
        return dt.date()
    except (ValueError, OverflowError, TypeError):
        return None


def parse_diary_text(
    text: str,
    timezone: str = "UTC",
    locale: str = "en",
) -> dict[str, Any]:
    """
    Split diary into segments with inferred dates.

    Args:
        text: Raw pasted diary.
        timezone: Hint only (logged in output; parsing uses reference date).
        locale: Hint for future use.
    """
    ref = _default_reference_date()
    lines = [ln.rstrip() for ln in text.strip().splitlines()]
    segments: list[dict[str, Any]] = []
    current_date: date | None = None
    buf: list[str] = []
    confidence = 0.55

    def flush() -> None:
        nonlocal buf, current_date, confidence
        if current_date is None or not buf:
            return
        segments.append(
            {
                "date": current_date.isoformat(),
                "confidence": round(confidence, 2),
                "lines": buf.copy(),
            }
        )
        buf = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        matched_date: date | None = None
        new_conf = 0.55
        for pat in DATE_HEADER_PATTERNS:
            m = pat.match(stripped)
            if m:
                d_raw = m.group("d")
                matched_date = _parse_date_token(d_raw, ref)
                new_conf = 0.85
                break
        if matched_date is not None:
            flush()
            current_date = matched_date
            confidence = new_conf
            continue
        if current_date is None:
            current_date = ref
            confidence = 0.45
        buf.append(stripped)

    flush()

    if not segments and lines:
        joined = "\n".join(lines)
        segments.append(
            {
                "date": ref.isoformat(),
                "confidence": 0.4,
                "lines": [ln.strip() for ln in joined.splitlines() if ln.strip()],
            }
        )

    return {
        "timezone": timezone,
        "locale": locale,
        "reference_date": ref.isoformat(),
        "segments": segments,
        "disclaimer": "Dates are heuristic; verify against your calendar.",
    }


def structure_meals(
    diary_text: str = "",
    segments_json: str = "",
) -> dict[str, Any]:
    """
    Map lines to meal types and item lists.

    Provide either raw `diary_text` or JSON string from parse_diary_text (`segments` array).
    """
    segments: list[dict[str, Any]]
    if segments_json.strip():
        payload = json.loads(segments_json)
        if isinstance(payload, dict) and "segments" in payload:
            segments = payload["segments"]
        elif isinstance(payload, list):
            seg_date = _default_reference_date().isoformat()
            lines = payload if payload and isinstance(payload[0], str) else []
            segments = [{"date": seg_date, "lines": lines, "confidence": 0.5}]
        elif isinstance(payload, dict):
            segments = payload.get("segments", [])
        else:
            segments = []
    else:
        parsed = parse_diary_text(diary_text)
        segments = parsed["segments"]

    days_out: list[dict[str, Any]] = []

    for seg in segments:
        d = seg.get("date", _default_reference_date().isoformat())
        lines: list[str] = seg.get("lines", [])
        meal_blocks: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None

        for line in lines:
            ml = MEAL_LEADER.match(line)
            if ml:
                if current and (current["items"] or current.get("notes")):
                    meal_blocks.append(current)
                current = None
                mtype = ml.group(1).lower()
                if mtype == "tea":
                    mtype = "snack"
                rest = (ml.group(2) or "").strip()
                known = {"breakfast", "lunch", "dinner", "snack"}
                mt = mtype if mtype in known else "unknown"
                current = {
                    "meal_type": mt,
                    "time_local": None,
                    "items": _split_items(rest) if rest else [],
                    "notes": None,
                }
                tm = TIME_INLINE.search(line)
                if tm:
                    current["time_local"] = tm.group(1)
                continue
            tm = TIME_INLINE.search(line)
            if current is None:
                current = {
                    "meal_type": "unknown",
                    "time_local": tm.group(1) if tm else None,
                    "items": _split_items(line),
                    "notes": None,
                }
            else:
                if not current["items"]:
                    current["items"] = _split_items(line)
                else:
                    extra = _split_items(line)
                    current["items"].extend(extra)
        if current and (current["items"] or current.get("notes")):
            meal_blocks.append(current)
        current = None

        if not meal_blocks and lines:
            meal_blocks.append(
                {
                    "meal_type": "unknown",
                    "time_local": None,
                    "items": _split_items(" ".join(lines)),
                    "notes": "Unstructured block",
                }
            )

        days_out.append(
            {
                "date": d,
                "meals": meal_blocks,
                "segment_confidence": seg.get("confidence"),
            }
        )

    return {
        "days": days_out,
        "disclaimer": "Meal boundaries are heuristic; edit items in your client if needed.",
    }


def _split_items(blob: str) -> list[str]:
    blob = blob.strip()
    if not blob:
        return []
    parts = re.split(r",|\band\b|\+|/", blob, flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def diary_text_to_days(diary_text: str) -> list[dict[str, Any]]:
    """Convenience: parse + structure in one step."""
    structured = structure_meals(diary_text=diary_text)
    return structured["days"]
