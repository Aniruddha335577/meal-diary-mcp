"""Pydantic models for diary JSON validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MealStructured(BaseModel):
    """One meal block."""

    meal_type: Literal["breakfast", "lunch", "dinner", "snack", "unknown"] = "unknown"
    time_local: str | None = None
    items: list[str] = Field(default_factory=list)
    notes: str | None = None


class DayStructured(BaseModel):
    """Structured food diary for one calendar day."""

    date: str
    meals: list[MealStructured] = Field(default_factory=list)


class DiaryWeek(BaseModel):
    """Container for multi-day structured diaries."""

    days: list[DayStructured] = Field(default_factory=list)


class DailyTotals(BaseModel):
    """Rollup totals for one day."""

    date: str
    total_kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    assumptions: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)
    confidence_notes: list[str] = Field(default_factory=list)
