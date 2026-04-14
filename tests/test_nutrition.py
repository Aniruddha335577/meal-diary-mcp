"""Tests for nutrition normalization and local matching."""

from meal_diary_mcp.nutrition import estimate_items, normalize_food_phrase


def test_normalize_food_phrase_strips_cans_of():
    assert normalize_food_phrase("cans of milk") == "milk"
    assert normalize_food_phrase("CAN OF beans") == "beans"


def test_estimate_two_cans_of_milk_resolves_locally():
    out = estimate_items(["2 cans of milk"])
    assert not out["unresolved_items"]
    assert out["breakdown"][0]["matched_id"] == "milk_2pct"
    assert out["breakdown"][0]["source"] == "local_reference"
    assert out["breakdown"][0]["portion_g"] == 400.0


def test_estimate_mars_bar_resolves_locally():
    out = estimate_items(["Mars bar"])
    assert not out["unresolved_items"]
    assert out["breakdown"][0]["matched_id"] == "chocolate_bar"
