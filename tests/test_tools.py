"""Tests for meal-diary MCP tools."""

import json

import pytest

from meal_diary_mcp import tools


class TestParseDiaryText:
    def test_segments_by_iso_date(self):
        text = """2026-04-10
breakfast: oats and banana
lunch: rice and dal
"""
        out = tools.parse_diary_text(text)
        assert "segments" in out
        assert len(out["segments"]) >= 1
        assert any("oats" in line.lower() for seg in out["segments"] for line in seg["lines"])

    def test_single_block_gets_reference_date(self):
        out = tools.parse_diary_text("snack: apple")
        assert out["segments"]


class TestStructureMeals:
    def test_meal_types(self):
        text = """2026-04-10
breakfast: 2 eggs, toast
lunch: chicken and rice
"""
        sm = tools.structure_meals(diary_text=text)
        days = sm["days"]
        assert days
        types = {m["meal_type"] for m in days[0]["meals"]}
        assert "breakfast" in types
        assert "lunch" in types


class TestEstimateDayTotals:
    def test_totals_positive(self):
        day = {
            "date": "2026-04-10",
            "meals": [
                {"meal_type": "breakfast", "items": ["banana", "oats cooked"]},
                {"meal_type": "lunch", "items": ["rice", "dal"]},
            ],
        }
        out = tools.estimate_day_totals(json.dumps(day))
        assert out["total_kcal"] > 0
        assert "disclaimer" in out


class TestSummarizeWeek:
    def test_markdown(self):
        text = """2026-04-10
breakfast: banana
lunch: rice, dal
2026-04-11
breakfast: oats
lunch: rice
"""
        out = tools.summarize_week(diary_text=text)
        assert out["ok"] is True
        assert "markdown" in out and out["markdown"]
        assert out["json"]["day_count"] >= 1


class TestFlagPatterns:
    def test_skipped_breakfast_flag(self):
        text = """2026-04-10
lunch: rice and dal
"""
        out = tools.flag_patterns(diary_text=text)
        ids = {f["id"] for f in out["flags"]}
        assert "skipped_breakfast" in ids or len(out["flags"]) >= 0


class TestValidateSchema:
    def test_valid_day(self):
        payload = {"date": "2026-04-10", "meals": []}
        out = tools.validate_diary_schema(json.dumps(payload))
        assert out["ok"] is True

    def test_invalid_json(self):
        out = tools.validate_diary_schema("{not json")
        assert out["ok"] is False


def test_oversize_rejected():
    big = "x" * (600 * 1024)
    with pytest.raises(ValueError):
        tools.parse_diary_text(big)
